"""Evaluate explicitly declared observations with a frozen risk model; never fit.

Input provenance is declared by the operator, not independently authenticated.
Only observed zero-extra-reserve outcomes can test the model's reference target.
"""

from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

import numpy as np
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StrictBool, model_validator

from t1fx.domain import Currency, PositiveMinor, Snapshot, Trade
from t1fx.features import matrix, snapshot_weights, transform
from t1fx.model_metrics import clustered_intervals, evaluate
from t1fx.models import RiskModel
from t1fx.pipeline import _code_hash
from t1fx.storage import RunStore, digest


class Observation(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    as_of: AwareDatetime
    remaining_obligation_minor: int = Field(ge=0, strict=True)
    instruction_state: Literal["EXECUTED", "ALLOCATED", "CONFIRMED", "AFFIRMED", "INSTRUCTED"]
    ssi_status: Literal["UNKNOWN", "MISMATCH", "VALID"]
    observed_settled: StrictBool
    pool_usable_minor: int = Field(strict=True)


class ObservedFXReceipt(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    fx_leg_id: str = Field(min_length=1)
    sell_currency: Currency
    buy_currency: Currency
    buy_amount_minor: PositiveMinor
    expected_credit_at: AwareDatetime
    credited_at: AwareDatetime | None = None
    known_at: AwareDatetime | None = None


class ObservedTrade(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    trade: Trade
    observations: list[Observation] = Field(min_length=1, max_length=20)
    fx_receipts: list[ObservedFXReceipt] = Field(default_factory=list, max_length=20)
    missed_contractual_deadline: StrictBool
    settled_at: AwareDatetime | None
    outcome_known_at: AwareDatetime

    @model_validator(mode="after")
    def chronology(self):
        deadline = self.trade.contractual_deadline_at
        if self.outcome_known_at < deadline:
            raise ValueError("Outcome must be mature at the contractual deadline")
        if (
            self.settled_at is not None
            and not self.trade.executed_at <= self.settled_at <= self.outcome_known_at
        ):
            raise ValueError("Settlement must follow execution and be known by outcome time")
        failed = self.settled_at is None or self.settled_at > deadline
        if self.missed_contractual_deadline != failed:
            raise ValueError("Failure label disagrees with the observed settlement timestamp")
        times = [o.as_of for o in self.observations]
        if len(set(times)) != len(times):
            raise ValueError("Duplicate trade observation time")
        for observation in self.observations:
            if not self.trade.available_at <= observation.as_of < deadline:
                raise ValueError("Observation must follow trade availability and precede deadline")
            if observation.remaining_obligation_minor > self.trade.settlement_amount_minor:
                raise ValueError("Remaining obligation exceeds trade amount")
            if observation.observed_settled:
                if (
                    observation.remaining_obligation_minor
                    or self.settled_at is None
                    or self.settled_at > observation.as_of
                ):
                    raise ValueError("Observed settlement is inconsistent with the known position")
            elif not observation.remaining_obligation_minor:
                raise ValueError("An unsettled trade requires a remaining obligation")
        for receipt in self.fx_receipts:
            if receipt.sell_currency == receipt.buy_currency:
                raise ValueError("FX receipt must exchange different currencies")
            if receipt.known_at is not None and receipt.known_at > self.outcome_known_at:
                raise ValueError("FX receipt observation must precede outcome maturity")
            if (
                receipt.credited_at is not None
                and receipt.known_at is not None
                and receipt.known_at < receipt.credited_at
            ):
                raise ValueError("FX receipt cannot be known before it was credited")
        return self


class ExternalEvaluation(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    schema_version: Literal["1.0"] = "1.0"
    namespace: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,40}$")
    origin: Literal["operator_declared_observed", "synthetic_example"]
    source_description: str = Field(min_length=10, max_length=2000)
    reference_policy_id: Literal["fixed-0"]
    zero_extra_reserve_confirmed: StrictBool
    observation_timestamps_confirmed: StrictBool
    trades: list[ObservedTrade] = Field(min_length=1, max_length=20000)

    @model_validator(mode="after")
    def unique_trades(self):
        if not self.zero_extra_reserve_confirmed or not self.observation_timestamps_confirmed:
            raise ValueError("Confirm zero extra reserve and observation-time provenance")
        if len({t.trade.trade_id for t in self.trades}) != len(self.trades):
            raise ValueError("Duplicate trade identity")
        if sum(len(t.observations) for t in self.trades) > 40000:
            raise ValueError("At most 40,000 observations are supported")
        if len({t.trade.bucket.currency for t in self.trades}) != 1:
            raise ValueError("Evaluate one settlement currency at a time")
        balances = {}
        for record in self.trades:
            for observation in record.observations:
                key = (
                    record.trade.bucket.cash_pool_id,
                    record.trade.bucket.currency,
                    observation.as_of,
                )
                if key in balances and balances[key] != observation.pool_usable_minor:
                    raise ValueError(
                        "Cash balance disagrees for the same pool and observation time"
                    )
                balances[key] = observation.pool_usable_minor
        return self


def evaluate_external(root: Path, model_id: str, payload: ExternalEvaluation, *, evaluated_at=None):
    evaluated_at = evaluated_at or datetime.now(UTC)
    if evaluated_at.tzinfo is None or any(
        t.outcome_known_at > evaluated_at for t in payload.trades
    ):
        raise ValueError("All evaluation labels must have matured before evaluation time")
    model = RiskModel(root, model_id)
    frozen = digest(model.artifacts)
    prefix = f"external:{payload.namespace}:"
    if any(
        h["trade_id"].startswith(prefix) or h["counterparty_id"].startswith(prefix)
        for h in model.artifacts["history.json"]
    ):
        raise ValueError(
            "External namespace overlaps frozen training history; choose another namespace"
        )
    rows, trades, labels = [], {}, []
    for record in payload.trades:
        original = record.trade
        # Avoid accidentally interpreting external identifiers as synthetic training history.
        trade = original.model_copy(
            update={
                "trade_id": f"external:{payload.namespace}:{original.trade_id}",
                "counterparty_id": f"external:{payload.namespace}:{original.counterparty_id}",
            }
        )
        trades[trade.trade_id] = trade.model_dump(mode="json")
        for observation in record.observations:
            snapshot = Snapshot(
                trade_id=trade.trade_id,
                bucket=trade.bucket,
                horizon_at=trade.contractual_deadline_at,
                minutes_to_affirmation_cutoff=(
                    trade.affirmation_cutoff_at - observation.as_of
                ).total_seconds()
                / 60,
                minutes_to_settlement_deadline=(
                    trade.contractual_deadline_at - observation.as_of
                ).total_seconds()
                / 60,
                **observation.model_dump(),
            )
            rows.append(
                snapshot.model_dump(mode="json")
                | {
                    "reference_policy_id": "fixed-0",
                    "scenario_id": trade.contractual_deadline_at.astimezone(UTC).date().isoformat(),
                }
            )
            labels.append(int(record.missed_contractual_deadline))
    predictions = model.predict(
        rows, trades
    )  # Includes schema, currency and calibration-maturity checks.
    scores = np.asarray([p["p_fail_any"] for p in predictions])
    metrics = evaluate(rows, labels, scores, trades)
    intervals = clustered_intervals(rows, np.asarray(labels), scores)
    from t1fx.features import FEATURES

    x = transform(
        matrix(rows, trades, model.artifacts["history.json"]), model.artifacts["preprocessing.json"]
    )
    weights = snapshot_weights(rows)
    shifts = [
        {
            "feature": name,
            "mean_standardized_value": float(np.average(x[:, i], weights=weights)),
            "fraction_beyond_three_training_scales": float(
                np.average(np.abs(x[:, i]) > 3, weights=weights)
            ),
        }
        for i, name in enumerate(FEATURES)
    ]
    if digest(model.artifacts) != frozen:
        raise ValueError("Frozen model changed during evaluation")
    report = {
        "origin": payload.origin,
        "accuracy_scope": (
            "synthetic_example"
            if payload.origin == "synthetic_example"
            else "operator_declared_observed_unverified"
        ),
        "source_description": payload.source_description,
        "independently_verified_source": False,
        "model_id": model_id,
        "frozen_model_hash": frozen,
        "input_hash": digest(payload.model_dump(mode="json")),
        "evaluated_at": evaluated_at.isoformat(),
        "code_hash": _code_hash(),
        "reference_policy_id": "fixed-0",
        "metrics": metrics,
        "intervals": intervals,
        "feature_shift": shifts,
        "trade_count": len(trades),
        "observations": len(rows),
        "fx_receipt_records": sum(len(t.fx_receipts) for t in payload.trades),
        "limitations": [
            "Source and zero-extra-reserve policy are operator attestations, not independently verified.",
            "External counterparties use a separate namespace and the frozen model cold-start prior.",
            "No calibration, thresholds or parameters were fitted using this cohort.",
            "Feature-shift statistics are descriptive; three training scales is not a significance test.",
            "Known deadline outcomes only; recovery censoring and post-funding outcomes are not substituted.",
        ],
    }
    record_id = RunStore(root / "external_validations").publish(
        {
            "report.json": report,
            "input.json": payload.model_dump(mode="json"),
            "predictions.json": predictions,
        },
        {"kind": "external-evaluation", "model_id": model_id},
    )
    return {"validation_id": record_id, "report": report}


def example_from_dataset(root: Path, dataset_id: str) -> ExternalEvaluation:
    """Create a labelled example from saved test rows, never claim it is observed data."""
    import json

    from t1fx.datasets import validate_dataset

    manifest = validate_dataset(root, dataset_id, reuse_verified=True)
    directory = root / "datasets" / dataset_id

    def table(name):
        return json.loads((directory / manifest["tables"][name]["json"]).read_text())

    outcomes = {r["trade_id"]: r for r in table("outcomes")}
    credits = {
        r["fx_leg_id"]: r for r in table("events") if r["event_type"] == "FX_CREDITED"
    }
    observations = {}
    for row in table("snapshots"):
        if row["split"] == "test":
            observations.setdefault(row["trade_id"], []).append(
                {field: row[field] for field in Observation.model_fields}
            )
    records = []
    for path in sorted((directory / "scenarios").glob("*.json")):
        scenario = json.loads(path.read_text())
        legs_by_trade = {}
        for leg in scenario.get("fx_legs", ()):
            if leg.get("trade_id"):
                legs_by_trade.setdefault(leg["trade_id"], []).append(leg)
        for trade in scenario["trades"]:
            if trade["trade_id"] not in observations:
                continue
            outcome = outcomes[trade["trade_id"]]
            receipts = []
            for leg in legs_by_trade.get(trade["trade_id"], ()):
                credit = credits.get(leg["fx_leg_id"])
                receipts.append(
                    {
                        "fx_leg_id": leg["fx_leg_id"],
                        "sell_currency": leg["sell_currency"],
                        "buy_currency": leg["bucket"]["currency"],
                        "buy_amount_minor": leg["buy_amount_minor"],
                        "expected_credit_at": leg["expected_credit_at"],
                        "credited_at": credit["event_time"] if credit else None,
                        "known_at": credit["available_at"] if credit else None,
                    }
                )
            records.append(
                {
                    "trade": trade,
                    "observations": observations[trade["trade_id"]],
                    "fx_receipts": receipts,
                    **{
                        key: outcome[key]
                        for key in ("missed_contractual_deadline", "settled_at", "outcome_known_at")
                    },
                }
            )
    return ExternalEvaluation(
        namespace="example",
        origin="synthetic_example",
        source_description=f"Synthetic held-out examples from {dataset_id}; not bank records.",
        reference_policy_id="fixed-0",
        zero_extra_reserve_confirmed=True,
        observation_timestamps_confirmed=True,
        trades=records,
    )
