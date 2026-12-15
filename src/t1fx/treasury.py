"""Opt-in rolling treasury replay; single-day simulation remains unchanged."""

from dataclasses import dataclass, field

from t1fx.domain import Bucket, OpeningCash, Scenario
from t1fx.simulator import SimulationResult, simulate


@dataclass(frozen=True)
class TreasuryDay:
    scenario_id: str
    opening_minor: dict[str, int]
    closing_minor: dict[str, int]
    result: SimulationResult
    bridge_outstanding_minor: dict[str, int] = field(default_factory=dict)


def simulate_rolling(
    scenarios: tuple[Scenario, ...],
    *,
    funding_by_scenario: tuple[dict[Bucket, int], ...] | None = None,
    bridge_capacity: dict[Bucket, int] | None = None,
) -> tuple[TreasuryDay, ...]:
    """Replay chronological scenarios, carrying cash balances and unpaid bridge draws.

    This is deliberately an opt-in entry point: datasets made under independent-day
    assumptions keep their original labels and are never silently reinterpreted.
    A window boundary never creates repayment cash.
    """
    if not scenarios:
        return ()
    if funding_by_scenario is not None and len(funding_by_scenario) != len(scenarios):
        raise ValueError("Supply one funding map per rolling window")
    ordered = tuple(sorted(scenarios, key=lambda scenario: scenario.starts_at))
    if ordered != scenarios:
        raise ValueError("Rolling scenarios must be supplied in chronological order")
    balances: dict = {}
    outstanding_bridge: dict[Bucket, int] = {}
    days = []
    for index, scenario in enumerate(scenarios):
        opening = tuple(
            OpeningCash(bucket=row.bucket, amount_minor=balances.get(row.bucket, row.amount_minor))
            for row in scenario.opening_cash
        )
        replay = scenario.model_copy(update={"opening_cash": opening})
        result = simulate(
            replay,
            funding=funding_by_scenario[index] if funding_by_scenario is not None else None,
            initial_bridge_outstanding=outstanding_bridge,
            bridge_capacity=bridge_capacity,
        )
        balances = dict(result.ledger.balances)
        outstanding_bridge = dict(result.ledger.bridge_outstanding)
        days.append(
            TreasuryDay(
                scenario_id=scenario.scenario_id,
                opening_minor={bucket.key: amount for bucket, amount in result.ledger.opening.items()},
                closing_minor={bucket.key: amount for bucket, amount in balances.items()},
                result=result,
                bridge_outstanding_minor={
                    bucket.key: amount for bucket, amount in outstanding_bridge.items()
                },
            )
        )
    return tuple(days)
