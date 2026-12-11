from copy import deepcopy

import numpy as np
import pytest

from t1fx.features import FEATURES, feature_row, fit_preprocessing, snapshot_weights, transform
from t1fx.fixtures import three_trade_scenario
from t1fx.simulator import simulate
from t1fx.snapshots import build_snapshots


def observation():
    scenario = three_trade_scenario()
    snapshot = build_snapshots(simulate(scenario), scenario.decision_at)[0]
    trade = next(t for t in scenario.trades if t.trade_id == snapshot.trade_id)
    return snapshot.model_dump(mode="json") | {"reference_policy_id": "fixed-0"}, trade.model_dump(
        mode="json"
    )


def test_history_is_point_in_time_and_smoothed_by_hand():
    row, trade = observation()
    history = [
        {
            "trade_id": "old-1",
            "counterparty_id": trade["counterparty_id"],
            "known_at": "2026-10-12T00:00:00Z",
            "failed": 1,
        },
        {
            "trade_id": "old-2",
            "counterparty_id": "someone-else",
            "known_at": "2026-10-12T00:00:00Z",
            "failed": 0,
        },
        {
            "trade_id": "future",
            "counterparty_id": trade["counterparty_id"],
            "known_at": "2026-10-20T00:00:00Z",
            "failed": 1,
        },
    ]
    values = feature_row(row, trade, history)
    assert values[FEATURES.index("counterparty_fail_rate")] == pytest.approx(6 / 11)
    assert values[FEATURES.index("log_counterparty_count")] == pytest.approx(np.log(2))
    mutated = deepcopy(history)
    mutated[-1]["failed"] = 0
    mutated.append(history[0] | {"trade_id": "boundary", "known_at": row["as_of"]})
    assert feature_row(row, trade, mutated) == values
    # Extra hidden columns are never read by the feature function.
    assert (
        feature_row(row | {"late_confirmation": True, "settled_at": "2099-01-01"}, trade, history)
        == values
    )


def test_indexed_history_matches_dated_scan_with_duplicates_self_and_timezone_boundaries():
    from datetime import UTC, datetime, timedelta

    from t1fx.features import HistoryIndex, timestamp

    rng = np.random.default_rng(42)
    start = datetime(2026, 1, 1, tzinfo=UTC)
    history = [
        {
            "trade_id": f"t{int(rng.integers(20))}",
            "counterparty_id": f"cp{int(rng.integers(5))}",
            "known_at": (start + timedelta(hours=int(rng.integers(100)))).isoformat(),
            "failed": int(rng.integers(2)),
        }
        for _ in range(250)
    ]
    # Deliberately repeat IDs and timestamps; historical rows are excluded by trade identity.
    index = HistoryIndex(history[::-1])
    for hour in range(101):
        at = start + timedelta(hours=hour)
        for trade_id, cp in [("t1", "cp1"), ("new", "cp3"), ("t2", "new")]:
            visible = [
                h for h in history if timestamp(h["known_at"]) < at and h["trade_id"] != trade_id
            ]
            prior = sum(h["failed"] for h in visible) / len(visible) if visible else 0.5
            peers = [h for h in visible if h["counterparty_id"] == cp]
            assert index.features(trade_id, cp, at) == (
                (sum(h["failed"] for h in peers) + 10 * prior) / (len(peers) + 10),
                len(peers),
            )
    boundary = HistoryIndex(
        [
            {
                "trade_id": "x",
                "counterparty_id": "cp",
                "known_at": "2026-01-01T05:30:00+05:30",
                "failed": 1,
            }
        ]
    )
    assert boundary.features("new", "cp", start) == (0.5, 0)


def test_wrong_policy_and_unavailable_trade_are_rejected():
    row, trade = observation()
    with pytest.raises(ValueError, match="reference-policy"):
        feature_row(row | {"reference_policy_id": "lp"}, trade, [])
    with pytest.raises(ValueError, match="unavailable"):
        feature_row(row, trade | {"available_at": "2099-01-01T00:00:00Z"}, [])
    with pytest.raises(ValueError, match="trade contract"):
        feature_row(row | {"horizon_at": "2099-01-01T00:00:00Z"}, trade, [])


def test_preprocessing_uses_trade_weights_and_constant_features():
    x = np.zeros((3, len(FEATURES)))
    x[:, 0] = [1, 3, 8]
    weights = snapshot_weights([{"trade_id": "a"}, {"trade_id": "a"}, {"trade_id": "b"}])
    preprocessing = fit_preprocessing(x, weights)
    assert preprocessing["mean"][0] == 5
    assert np.all(np.isfinite(transform(x, preprocessing)))


def test_non_usd_currency_is_rejected_until_model_is_trained():
    row, trade = observation()
    # Test EUR normalization
    trade_eur = trade | {"settlement_amount_minor": 100000}
    trade_eur["bucket"]["currency"] = "EUR"
    row_eur = row | {"currency": "EUR", "remaining_obligation_minor": 50000}
    row_eur["bucket"]["currency"] = "EUR"

    assert np.all(np.isfinite(feature_row(row_eur, trade_eur, [])))

    # Test JPY normalization (zero-decimal currency exponent)
    trade_jpy = trade | {"settlement_amount_minor": 150000000}
    trade_jpy["bucket"]["currency"] = "JPY"
    row_jpy = row | {"currency": "JPY", "remaining_obligation_minor": 75000000}
    row_jpy["bucket"]["currency"] = "JPY"

    with pytest.raises(ValueError, match="USD or EUR settlement"):
        feature_row(row_jpy, trade_jpy, [])
