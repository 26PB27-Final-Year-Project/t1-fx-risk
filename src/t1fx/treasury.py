"""Opt-in rolling treasury replay; single-day simulation remains unchanged."""

from dataclasses import dataclass

from t1fx.domain import OpeningCash, Scenario
from t1fx.simulator import SimulationResult, simulate


@dataclass(frozen=True)
class TreasuryDay:
    scenario_id: str
    opening_minor: dict[str, int]
    closing_minor: dict[str, int]
    result: SimulationResult


def simulate_rolling(scenarios: tuple[Scenario, ...]) -> tuple[TreasuryDay, ...]:
    """Replay chronological scenarios, carrying only known cash pool balances.

    This is deliberately a new entry point: datasets made under independent-day
    assumptions keep their original labels and are never silently reinterpreted.
    """
    if not scenarios:
        return ()
    ordered = tuple(sorted(scenarios, key=lambda scenario: scenario.starts_at))
    if ordered != scenarios:
        raise ValueError("Rolling scenarios must be supplied in chronological order")
    balances: dict = {}
    days = []
    for scenario in scenarios:
        opening = tuple(
            OpeningCash(bucket=row.bucket, amount_minor=balances.get(row.bucket, row.amount_minor))
            for row in scenario.opening_cash
        )
        replay = scenario.model_copy(update={"opening_cash": opening})
        result = simulate(replay)
        balances = dict(result.ledger.balances)
        days.append(
            TreasuryDay(
                scenario_id=scenario.scenario_id,
                opening_minor={bucket.key: amount for bucket, amount in result.ledger.opening.items()},
                closing_minor={bucket.key: amount for bucket, amount in balances.items()},
                result=result,
            )
        )
    return tuple(days)
