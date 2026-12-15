"""Deterministic, whole-trade simulation with parallel instruction/SSI/cash tracks."""

import heapq
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal

from t1fx.domain import Bucket, Event, EventType, OpeningCash, Outcome, Posting, Scenario, whole
from t1fx.ledger import Ledger
from t1fx.securities import SecurityLedger, SecurityPosition


@dataclass
class TradeState:
    instruction: str = "EXECUTED"
    ssi: str = "UNKNOWN"
    settled_at: datetime | None = None
    failed: bool | None = None
    reasons: tuple[str, ...] = ()
    used_fallback: bool = False


@dataclass
class SimulationResult:
    scenario: Scenario
    as_of: datetime
    ledger: Ledger
    events: list[Event]
    states: dict[str, TradeState]
    outcomes: list[Outcome]
    bridge_costs: dict[Bucket, Decimal] = field(default_factory=dict)
    bridge_outstanding_minor: dict[Bucket, int] = field(default_factory=dict)
    fx_source_ledger: Ledger | None = None
    fx_claims_minor: dict[str, int] = field(default_factory=dict)
    security_ledger: SecurityLedger | None = None
    remaining_obligations_minor: dict[str, int] = field(default_factory=dict)


def simulate(
    scenario: Scenario,
    *,
    until: datetime | None = None,
    funding: dict[Bucket, int] | None = None,
    initial_bridge_outstanding: dict[Bucket, int] | None = None,
    bridge_capacity: dict[Bucket, int] | None = None,
) -> SimulationResult:
    end = until or scenario.ends_at
    if end.tzinfo is None or not scenario.starts_at <= end <= scenario.ends_at:
        raise ValueError("Simulation end must be timezone-aware and within the scenario")
    funding = funding or {}
    if any(type(amount) is not int or amount < 0 for amount in funding.values()):
        raise ValueError("Funding must be nonnegative integer minor units")
    ledger = Ledger(
        scenario.opening_cash,
        initial_bridge_outstanding=initial_bridge_outstanding,
        bridge_capacity=bridge_capacity,
    )
    security_ledger = (
        SecurityLedger(
            tuple(
                SecurityPosition(row.book_id, row.security_id, row.quantity)
                for row in scenario.opening_securities
            )
        )
        if scenario.securities_mode == "inventory-v1"
        else None
    )
    source_buckets = {
        s.source_id: Bucket(cash_pool_id="FXSOURCE:" + s.source_id, currency=s.currency)
        for s in scenario.funding_sources
    }
    source_ledger = Ledger(
        tuple(
            OpeningCash(bucket=source_buckets[s.source_id], amount_minor=s.capacity_minor)
            for s in scenario.funding_sources
        )
    )
    states = {trade.trade_id: TradeState() for trade in scenario.trades}
    trades = {trade.trade_id: trade for trade in scenario.trades}
    legs = {leg.fx_leg_id: leg for leg in scenario.fx_legs}
    valid_buckets = {trade.bucket for trade in scenario.trades}
    if set(funding) - valid_buckets:
        raise ValueError("Funding refers to an unknown cash pool")
    recorded: list[Event] = []
    # phase 0: prerequisites/credits; 1: funding; 2: settlement; 3: deadline.
    queue: list[tuple] = []
    serial = 0
    scheduled_attempts: set[tuple[datetime, Bucket]] = set()
    by_bucket: dict[Bucket, list] = {}
    for trade in sorted(
        scenario.trades,
        key=lambda t: (
            t.contractual_deadline_at,
            t.executed_at,
            t.trade_id,
        ),
    ):
        by_bucket.setdefault(trade.bucket, []).append(trade)
    first_open = {
        bucket: min(t.settlement_open_at for t in rows) for bucket, rows in by_bucket.items()
    }

    def push(at, phase, kind, payload, sequence=0, identifier=""):
        nonlocal serial
        serial += 1
        heapq.heappush(queue, (at, phase, sequence, identifier, serial, kind, payload))

    def attempt(at, bucket):
        key = (at, bucket)
        if (
            bucket in first_open
            and first_open[bucket] <= at <= end
            and key not in scheduled_attempts
        ):
            scheduled_attempts.add(key)
            push(at, 2, "attempt", bucket)

    for event in scenario.events:
        push(event.event_time, 0, "event", event, event.sequence, event.event_id)
    for leg in scenario.fx_legs:
        # Source commitments are prefunded. Booking spends that source balance;
        # a missing target receipt leaves an outstanding FX claim, not a refund.
        push(max(scenario.starts_at, leg.booked_at), -1, "fx_source", leg)
    for trade in scenario.trades:
        attempt(trade.settlement_open_at, trade.bucket)
        push(trade.contractual_deadline_at, 3, "deadline", trade.trade_id)
    for window in scenario.settlement_windows:
        for bucket, rows in by_bucket.items():
            if any(trade.market_profile_id == window.market_profile_id for trade in rows):
                attempt(window.opens_at, bucket)
    if funding or initial_bridge_outstanding:
        push(scenario.decision_at, 1, "fund", None)
    push(end, 4, "end", None)
    bridge_costs: dict[Bucket, Decimal] = {}
    fx_claims: dict[str, int] = {}
    last_at = scenario.starts_at
    remaining_cash = {trade.trade_id: trade.settlement_amount_minor for trade in scenario.trades}
    remaining_qty = {trade.trade_id: trade.security_quantity for trade in scenario.trades}
    fill_count = {trade.trade_id: 0 for trade in scenario.trades}
    if scenario.securities_mode == "inventory-v1" and scenario.netting_enabled:
        groups: dict[tuple[Bucket, str], list] = {}
        for trade in sorted(
            scenario.trades,
            key=lambda t: (t.contractual_deadline_at, t.executed_at, t.trade_id),
        ):
            groups.setdefault((trade.bucket, trade.security_id), []).append(trade)
        for group in groups.values():
            buys = [t for t in group if t.side == "BUY"]
            sells = [t for t in group if t.side == "SELL"]
            for buy in buys:
                for sell in sells:
                    offset = min(remaining_qty[buy.trade_id], remaining_qty[sell.trade_id])
                    if offset <= 0:
                        continue
                    buy_cash_off = (
                        remaining_cash[buy.trade_id] * offset // remaining_qty[buy.trade_id]
                    )
                    sell_cash_off = (
                        remaining_cash[sell.trade_id] * offset // remaining_qty[sell.trade_id]
                    )
                    remaining_qty[buy.trade_id] -= offset
                    remaining_qty[sell.trade_id] -= offset
                    remaining_cash[buy.trade_id] -= buy_cash_off
                    remaining_cash[sell.trade_id] -= sell_cash_off

    def repay(bucket: Bucket, at: datetime, *, buffer: int = 0):
        """Repay only free cash; reservations and exogenous receipts stay intact."""
        ledger.repay_bridge(f"repay:{bucket.key}:{at.isoformat()}", bucket, at, buffer_minor=buffer)

    def emit(kind: EventType, trade_id: str, at: datetime, known_at: datetime | None = None):
        recorded.append(
            Event(
                event_id=f"derived:{kind}:{trade_id}",
                event_type=kind,
                trade_id=trade_id,
                event_time=at,
                available_at=known_at or at,
            )
        )

    def delivery_book(trade):
        return trade.bucket.cash_pool_id if trade.side == "SELL" else "DELIVERY"

    def blockers(trade, state):
        reasons = []
        if state.instruction != "INSTRUCTED":
            reasons.append("INSTRUCTIONS_INCOMPLETE")
        if state.ssi != "VALID":
            reasons.append("SSI_INVALID_OR_UNKNOWN")
        if trade.side == "BUY" and ledger.free(trade.bucket) < remaining_cash[trade.trade_id]:
            reasons.append("INSUFFICIENT_FUNDING")
        if (
            security_ledger is not None
            and remaining_qty[trade.trade_id] > 0
            and security_ledger.available(delivery_book(trade), trade.security_id)
            < remaining_qty[trade.trade_id]
        ):
            reasons.append("SECURITIES_UNAVAILABLE")
        return tuple(reasons)

    def route_open(trade, at):
        return not scenario.settlement_windows or any(
            window.market_profile_id == trade.market_profile_id
            and window.opens_at <= at <= window.closes_at
            for window in scenario.settlement_windows
        )

    while queue:
        at, phase, _, _, _, kind, payload = heapq.heappop(queue)
        if at > end:
            break
        elapsed = Decimal(str((at - last_at).total_seconds())) / Decimal(86400)
        for bucket, amount in ledger.bridge_outstanding.items():
            bridge_costs[bucket] = bridge_costs.get(bucket, Decimal(0)) + (
                whole(amount, bucket.currency)
                * scenario.costs.annual_bridge_rate
                * elapsed
                / scenario.costs.day_count
            )
        last_at = at
        if kind == "fx_source":
            leg = payload
            source_ledger.post(
                Posting(
                    posting_id="fx-source:" + leg.fx_leg_id,
                    bucket=source_buckets[leg.funding_source_id],
                    amount_minor=-leg.sell_amount_minor,
                    effective_at=at,
                    available_at=max(at, leg.available_at),
                    kind="FX_SOURCE_DEBIT",
                    source_ref=leg.fx_leg_id,
                )
            )
            # Debit creates a receivable until the target-currency receipt posts.
            fx_claims[leg.fx_leg_id] = leg.buy_amount_minor
        elif kind == "event":
            event = payload
            recorded.append(event)
            if event.event_type == EventType.FX_CREDITED:
                leg = legs[event.fx_leg_id]
                ledger.post(
                    Posting(
                        posting_id=event.event_id,
                        bucket=leg.bucket,
                        amount_minor=leg.buy_amount_minor,
                        effective_at=at,
                        available_at=event.available_at,
                        kind="FX_CREDIT",
                        source_ref=leg.fx_leg_id,
                    )
                )
                fx_claims.pop(leg.fx_leg_id, None)
            else:
                state = states[event.trade_id]
                if event.event_type in (EventType.SSI_VALID, EventType.SSI_MISMATCH):
                    state.ssi = "VALID" if event.event_type == EventType.SSI_VALID else "MISMATCH"
                else:
                    previous = {
                        EventType.ALLOCATED: "EXECUTED",
                        EventType.CONFIRMED: "ALLOCATED",
                        EventType.AFFIRMED: "CONFIRMED",
                    }[event.event_type]
                    if state.instruction != previous:
                        raise ValueError(f"Invalid lifecycle transition for {event.trade_id}")
                    state.instruction = event.event_type.value
                    if event.event_type == EventType.AFFIRMED:
                        trade = trades[event.trade_id]
                        state.used_fallback = at > trade.affirmation_cutoff_at
                        delay = scenario.fallback_delay_minutes if state.used_fallback else 0
                        push(at + timedelta(minutes=delay), 0, "instruct", event)
            bucket = (
                legs[event.fx_leg_id].bucket if event.fx_leg_id else trades[event.trade_id].bucket
            )
            attempt(at, bucket)
        elif kind == "instruct":
            state = states[payload.trade_id]
            state.instruction = "INSTRUCTED"
            emit(EventType.INSTRUCTED, payload.trade_id, at, max(at, payload.available_at))
            attempt(at, trades[payload.trade_id].bucket)
        elif kind == "fund":
            for bucket, amount in sorted(funding.items(), key=lambda item: item[0].key):
                if amount:
                    ledger.draw_bridge(f"bridge:{bucket.key}", bucket, amount, at)
                    attempt(at, bucket)
            for bucket in sorted(ledger.bridge_outstanding, key=lambda b: b.key):
                attempt(at, bucket)
        elif kind == "attempt":
            scheduled_attempts.discard((at, payload))
            for trade in by_bucket[payload]:
                state = states[trade.trade_id]
                if (
                    state.settled_at
                    or at < trade.settlement_open_at
                    or not route_open(trade, at)
                ):
                    continue
                if security_ledger is None:
                    if blockers(trade, state):
                        continue
                    ledger.reserve(trade.trade_id, trade.bucket, trade.settlement_amount_minor)
                    ledger.settle(trade.trade_id, at)
                    remaining_cash[trade.trade_id] = 0
                    remaining_qty[trade.trade_id] = 0
                    state.settled_at = at
                    emit(EventType.SETTLED, trade.trade_id, at)
                else:
                    if state.instruction != "INSTRUCTED" or state.ssi != "VALID":
                        continue
                    tid = trade.trade_id
                    rem_qty = remaining_qty[tid]
                    rem_cash = remaining_cash[tid]
                    book = delivery_book(trade)
                    avail_sec = security_ledger.available(book, trade.security_id)
                    avail_cash = ledger.free(trade.bucket)
                    if scenario.partial_fill_allowed:
                        if rem_qty == 0:
                            fill_qty = 0
                            fill_cash = rem_cash if (trade.side == "SELL" or avail_cash >= rem_cash) else 0
                            if rem_cash > 0 and fill_cash == 0:
                                continue
                        else:
                            if trade.side == "BUY":
                                max_by_cash = (
                                    (avail_cash * rem_qty) // rem_cash if rem_cash > 0 else rem_qty
                                )
                                fill_qty = min(rem_qty, avail_sec, max_by_cash)
                            else:
                                fill_qty = min(rem_qty, avail_sec)
                            if fill_qty <= 0:
                                continue
                            fill_cash = rem_cash if fill_qty == rem_qty else (rem_cash * fill_qty) // rem_qty
                            if trade.side == "BUY" and fill_cash > avail_cash:
                                continue
                    else:
                        if blockers(trade, state):
                            continue
                        fill_qty = rem_qty
                        fill_cash = rem_cash
                    fill_count[tid] += 1
                    suffix = f":f{fill_count[tid]}" if fill_qty < rem_qty or fill_count[tid] > 1 else ""
                    if fill_qty > 0:
                        res_id = f"sec:{tid}{suffix}"
                        security_ledger.reserve_delivery(res_id, book, trade.security_id, fill_qty)
                        security_ledger.settle_delivery(res_id)
                        recipient = trade.bucket.cash_pool_id if trade.side == "BUY" else "DELIVERY"
                        security_ledger.receive_delivery(res_id, recipient, trade.security_id, fill_qty)
                    if fill_cash > 0:
                        if trade.side == "BUY":
                            cash_res = f"{tid}{suffix}"
                            ledger.reserve(cash_res, trade.bucket, fill_cash)
                            ledger.settle(cash_res, at)
                        else:
                            ledger.post(
                                Posting(
                                    posting_id=f"proceeds:{tid}{suffix}",
                                    bucket=trade.bucket,
                                    amount_minor=fill_cash,
                                    effective_at=at,
                                    available_at=at,
                                    kind="SALE_PROCEEDS",
                                    source_ref=tid,
                                )
                            )
                    remaining_qty[tid] -= fill_qty
                    remaining_cash[tid] -= fill_cash
                    if remaining_qty[tid] == 0 and remaining_cash[tid] == 0:
                        state.settled_at = at
                        emit(EventType.SETTLED, tid, at)
            if scenario.bridge_repayment_policy == "on-settlement-v1":
                pending_buy_minor = sum(
                    remaining_cash[t.trade_id]
                    for t in by_bucket[payload]
                    if t.side == "BUY" and states[t.trade_id].settled_at is None
                )
                repay(payload, at, buffer=pending_buy_minor)
            elif scenario.bridge_repayment_policy == "above-buffer-v1":
                repay(payload, at, buffer=scenario.bridge_repayment_buffer_minor)
        elif kind == "deadline":
            state = states[payload]
            state.failed = state.settled_at is None
            if state.failed:
                state.reasons = blockers(trades[payload], state)
                emit(EventType.DEADLINE_FAILED, payload, at)
        elif kind == "end" and end == scenario.ends_at:
            for bucket in list(ledger.bridge_outstanding):
                repay(bucket, at)

    ledger.assert_conserved()
    source_ledger.assert_conserved()
    if security_ledger is not None:
        security_ledger.assert_conserved()

    outcomes = []
    for trade in scenario.trades:
        state = states[trade.trade_id]
        late_days = max(
            Decimal(0),
            Decimal(
                str(((state.settled_at or end) - trade.contractual_deadline_at).total_seconds())
            )
            / Decimal(86400),
        )
        outcomes.append(
            Outcome(
                trade_id=trade.trade_id,
                missed_contractual_deadline=state.failed,
                settled_at=state.settled_at,
                failure_reasons=state.reasons,
                recovered_late=bool(state.failed and state.settled_at),
                censored=state.settled_at is None,
                late_cost=whole(trade.settlement_amount_minor, trade.bucket.currency)
                * scenario.costs.daily_late_rate
                * late_days,
                route_fee=whole(scenario.costs.fallback_fee_minor, trade.bucket.currency)
                if state.used_fallback
                else Decimal(0),
                currency=trade.bucket.currency,
            )
        )
    return SimulationResult(
        scenario,
        end,
        ledger,
        recorded,
        states,
        outcomes,
        bridge_costs,
        dict(ledger.bridge_outstanding),
        source_ledger,
        fx_claims,
        security_ledger,
        remaining_cash,
    )
