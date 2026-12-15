from pathlib import Path

import pytest

from t1fx.datasets import generate_release
from t1fx.domain import OpeningCash, OpeningSecurity, Scenario
from t1fx.fixtures import three_trade_scenario
from t1fx.generation import load_config
from t1fx.securities import SecurityLedger, SecurityPosition
from t1fx.simulator import simulate


def test_security_delivery_reservation_and_shortfall():
    ledger = SecurityLedger((SecurityPosition("book", "ABC", 10),))
    assert ledger.reserve_delivery("sell-1", "book", "ABC", 6)
    assert ledger.available("book", "ABC") == 4
    with pytest.raises(ValueError, match="SECURITIES_UNAVAILABLE"):
        ledger.reserve_delivery("sell-2", "book", "ABC", 5)
    ledger.settle_delivery("sell-1")
    assert ledger.positions[("book", "ABC")] == 4
    assert ledger.receive_delivery("buy-1", "book", "ABC", 3)
    assert ledger.positions[("book", "ABC")] == 7
    ledger.assert_conserved()


def test_settlement_requires_securities_partial_fill_and_netting():
    base = three_trade_scenario()
    trade = base.trades[0]
    # Without inventory in inventory-v1 mode, even a funded trade fails with SECURITIES_UNAVAILABLE.
    no_sec = base.model_copy(
        update={
            "securities_mode": "inventory-v1",
            "opening_securities": (),
        }
    )
    res_short = simulate(no_sec, funding={base.trades[2].bucket: 3_000_000})
    assert res_short.outcomes[0].missed_contractual_deadline is True
    assert "SECURITIES_UNAVAILABLE" in res_short.outcomes[0].failure_reasons

    # Partial-fill settles available shares & proportional cash, leaving the remainder open.
    partial_scen = no_sec.model_copy(
        update={
            "partial_fill_allowed": True,
            "opening_securities": (
                OpeningSecurity(book_id="DELIVERY", security_id=trade.security_id, quantity=60),
                OpeningSecurity(
                    book_id="DELIVERY", security_id=base.trades[1].security_id, quantity=100
                ),
                OpeningSecurity(
                    book_id="DELIVERY", security_id=base.trades[2].security_id, quantity=100
                ),
            ),
        }
    )
    res_partial = simulate(partial_scen, funding={base.trades[2].bucket: 3_000_000})
    assert res_partial.outcomes[0].missed_contractual_deadline is True
    assert res_partial.remaining_obligations_minor[trade.trade_id] == 400_000
    assert res_partial.security_ledger.positions[(trade.bucket.cash_pool_id, trade.security_id)] == 60

    # Netting offsetting BUY and SELL in the same pool & security settles with zero inventory and zero cash.
    sell_trade = trade.model_copy(
        update={
            "trade_id": "T-SELL-OFFSET",
            "side": "SELL",
        }
    )
    sell_events = tuple(
        e.model_copy(update={"event_id": f"sell:{e.event_id}", "trade_id": sell_trade.trade_id})
        for e in base.events
        if e.trade_id == trade.trade_id
    )
    net_scen = Scenario.model_validate(
        base.model_dump()
        | {
            "trades": (trade, sell_trade),
            "events": tuple(e for e in base.events if e.trade_id == trade.trade_id) + sell_events,
            "opening_cash": (OpeningCash(bucket=trade.bucket, amount_minor=0),),
            "fx_legs": (),
            "funding_sources": (),
            "securities_mode": "inventory-v1",
            "opening_securities": (),
            "netting_enabled": True,
        }
    )
    res_net = simulate(net_scen)
    assert all(o.missed_contractual_deadline is False for o in res_net.outcomes)


def test_securities_generation_writes_dedicated_data_card_line_while_default_stays_honest(tmp_path):
    default_cfg = load_config(Path("configs/generation/smoke.json")).model_copy(
        update={"trade_count": 80, "trading_days": 4}
    )
    default_manifest = generate_release(default_cfg, tmp_path, "json")
    default_card = (
        tmp_path / "datasets" / default_manifest["dataset_id"] / "data-card.md"
    ).read_text()
    assert "Securities are assumed available." in default_card

    sec_cfg = default_cfg.model_copy(
        update={
            "securities_mode": "inventory-v1",
            "security_shortage_rate": 0.25,
            "partial_fill_allowed": True,
            "netting_enabled": True,
            "security_sell_rate": 0.3,
        }
    )
    sec_manifest = generate_release(sec_cfg, tmp_path, "json")
    sec_card = (tmp_path / "datasets" / sec_manifest["dataset_id"] / "data-card.md").read_text()
    assert "Securities mechanisms: inventory-v1" in sec_card
    assert "partial_fill=True" in sec_card and "netting=True" in sec_card
