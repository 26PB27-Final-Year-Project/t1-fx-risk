"""Bounded, resumable multi-dataset studies on the existing worker queue."""

import json
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from t1fx.datasets import validate_dataset
from t1fx.experiments import csv_bytes, run_experiment
from t1fx.research_metrics import pairwise_policy_comparisons, policy_uncertainty
from t1fx.storage import RunStore, canonical_bytes, digest

DatasetId = Annotated[str, Field(pattern=r"^dataset-[0-9a-f]{20}$")]
Seed = Annotated[int, Field(strict=True, ge=0, le=2**32 - 1)]
Weight = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]


class StudyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    kind: Literal["study"] = "study"
    dataset_ids: list[DatasetId] = Field(min_length=1, max_length=5)
    budgets: list[Decimal] = Field(
        default_factory=lambda: [Decimal(0), Decimal(15000), Decimal(30000)],
        min_length=1,
        max_length=6,
    )
    forecast_seeds: list[Seed] = Field(
        default_factory=lambda: [7, 42, 101], min_length=1, max_length=5
    )
    common_shock_weights: list[Weight] = Field(
        default_factory=lambda: [0.5], min_length=1, max_length=3
    )
    scenario_count: int = Field(default=100, ge=1, le=500, strict=True)
    timing_bias_minutes: list[Annotated[int, Field(strict=True, ge=-1440, le=1440)]] = Field(
        default_factory=lambda: [0], min_length=1, max_length=3
    )
    cost_multipliers: list[Annotated[float, Field(ge=0, le=10, allow_inf_nan=False)]] = Field(
        default_factory=lambda: [1], min_length=1, max_length=3
    )
    train_risk: bool = True
    feature_ablations: bool = False
    timing_method: Literal[
        "empirical-route-survival-v1",
        "calibrated-route-timing-v1",
        "fitted-timing-dependence-v1",
    ] = "empirical-route-survival-v1"
    hypothesis: str = Field(default="", max_length=2000)

    @model_validator(mode="after")
    def valid_grid(self):
        if any(
            not b.is_finite() or not 0 <= b <= 100000000 or b * 100 != (b * 100).to_integral_value()
            for b in self.budgets
        ):
            raise ValueError("Budgets must be nonnegative USD amounts with at most two decimals")
        self.dataset_ids = sorted(set(self.dataset_ids))
        self.budgets = sorted(set(self.budgets))
        self.forecast_seeds = sorted(set(self.forecast_seeds))
        self.common_shock_weights = sorted(set(self.common_shock_weights))
        self.timing_bias_minutes = sorted(set(self.timing_bias_minutes))
        self.cost_multipliers = sorted(set(self.cost_multipliers))
        return self


def study_protocol_checks(root, request, episodes: int) -> dict:
    configs = []
    for dataset_id in request.dataset_ids:
        path = Path(root) / "datasets" / dataset_id / "resolved_config.json"
        if path.is_file():
            configs.append(json.loads(path.read_text()))
    distinct_seeds = sorted({cfg["seed"] for cfg in configs if "seed" in cfg})
    date_windows = sorted(
        {(cfg.get("start_date"), cfg.get("trading_days")) for cfg in configs}
    )
    stress_regimes = {
        (
            str(cfg.get("opening_cash_fraction")),
            cfg.get("funding_stress_rate"),
            str(cfg.get("funding_stress_fraction")),
            cfg.get("late_confirmation_rate"),
            cfg.get("ssi_mismatch_rate"),
            cfg.get("missed_fx_cutoff_rate"),
            cfg.get("fx_early_rate"),
            cfg.get("fx_on_time_rate"),
            cfg.get("fx_missing_rate"),
            cfg.get("fx_late_minutes"),
            tuple(
                (r.get("sell_currency"), r.get("buy_currency"), r.get("value_lag"), r.get("credit_time"))
                for r in cfg.get("fx_routes", ())
            ),
        )
        for cfg in configs
    }
    same_dates = len(date_windows) <= 1
    separate_stress = len(stress_regimes) <= 1
    hypothesis_recorded = bool(request.hypothesis.strip())
    flags = []
    if episodes < 10:
        flags.append(
            f"Only {episodes} independent held-out episodes (< 10); treat intervals as weak evidence."
        )
    if configs and len(distinct_seeds) < 3:
        flags.append(
            f"Only {len(distinct_seeds)} dataset seed(s) (< 3); add independent dataset seeds with identical dates instead of forecast repeats."
        )
    if not same_dates:
        flags.append("Selected datasets do not share identical start dates and trading-day counts.")
    if not separate_stress:
        flags.append(
            "Selected datasets mix different liquidity or operational stress assumptions; keep liquidity and operational stress in separate studies."
        )
    if not hypothesis_recorded:
        flags.append(
            "No pre-registered hypothesis recorded; write hypothesis and budgets before inspecting test outcomes."
        )
    return {
        "independent_episodes": episodes,
        "dataset_seeds": distinct_seeds,
        "same_dates": same_dates,
        "separate_stress_regimes": separate_stress,
        "hypothesis_preregistered": hypothesis_recorded,
        "budgets_preregistered": [str(b) for b in request.budgets],
        "flags": flags,
    }


def validate_study(root, request):
    from t1fx.workflow import WorkflowRequest, _scenario_compatibility, dataset_scenarios

    episodes = 0
    for dataset_id in request.dataset_ids:
        _, scenarios = dataset_scenarios(root, dataset_id)
        if not scenarios or any(
            {t.bucket.currency for t in s.trades} != {"USD"} for s in scenarios
        ):
            raise ValueError("Studies require held-out USD settlement scenarios")
        for scenario in scenarios:
            check = _scenario_compatibility(
                root,
                WorkflowRequest(
                    kind="compare", dataset_id=dataset_id, scenario_id=scenario.scenario_id
                ),
                scenarios,
                {},
            )
            if not check["eligible"]:
                raise ValueError("; ".join(check["reasons"]))
        episodes += len(scenarios)
    units = (
        episodes
        * len(request.budgets)
        * len(request.forecast_seeds)
        * len(request.common_shock_weights)
        * len(request.timing_bias_minutes)
        * len(request.cost_multipliers)
    )
    if units > 240:
        raise ValueError(
            f"Study needs {units} comparisons; limit is 240. Reduce datasets or grid sizes."
        )
    return {
        "episodes": episodes,
        "comparisons": units,
        "protocol_checks": study_protocol_checks(root, request, episodes),
    }


def execute_study(root, payload, checkpoint, progress):
    from t1fx.generation import FX_CACHE

    token = FX_CACHE.set(Path(root) / "fx_cache")
    try:
        return _execute(root, StudyRequest.model_validate(payload), checkpoint, progress)
    finally:
        FX_CACHE.reset(token)


def _execute(root, request, checkpoint, progress):
    from t1fx.models import ModelStore
    from t1fx.pipeline import _code_hash
    from t1fx.timing import load_model, train_timing
    from t1fx.training import train_model

    counts = validate_study(root, request)
    outputs = dict((checkpoint or {}).get("outputs", {}))
    rows, evaluations, provenance = [], {}, {}
    for dataset_id in request.dataset_ids:
        part = outputs.setdefault(dataset_id, {})
        progress("Validating dataset", outputs)
        manifest = validate_dataset(root, dataset_id, reuse_verified=True)
        provenance[dataset_id] = manifest
        if request.train_risk:
            if "risk_model_id" not in part:
                progress("Training risk model", outputs)
                part["risk_model_id"] = train_model(root, dataset_id)["model_id"]
                progress("Saved risk model", outputs)
            risk = ModelStore(root).read(part["risk_model_id"])
            evaluations[dataset_id] = {
                "risk_model_id": part["risk_model_id"],
                "risk_metrics": risk["metrics.json"],
                "training": risk["training_manifest.json"],
            }
        if "timing_model_id" not in part:
            progress("Training timing model", outputs)
            part["timing_model_id"] = train_timing(
                root, dataset_id, method=request.timing_method
            )["timing_model_id"]
            progress("Saved timing model", outputs)
        timing, metrics = load_model(root, part["timing_model_id"])
        evaluations.setdefault(dataset_id, {}).update(
            {
                "timing_model_id": part["timing_model_id"],
                "timing_metrics": metrics,
                "trained_through": timing.trained_through.isoformat(),
            }
        )
        if request.feature_ablations:
            from t1fx.ablations import run_ablations

            if "ablation_id" not in part:
                progress("Fitting feature-group ablations", outputs)
                part["ablation_id"] = run_ablations(root, dataset_id)
                progress("Saved feature-group ablations", outputs)
            evaluations[dataset_id]["ablations"] = RunStore(root / "ablations").read(
                part["ablation_id"], "ablation.json"
            )

        def report_progress(stage, unused):
            outputs["study_progress"] = {
                "completed": sum(
                    sum(k.startswith("study_comparison_") for k in outputs.get(d, {}))
                    for d in request.dataset_ids
                ),
                "total": counts["comparisons"],
            }
            progress(stage, outputs)

        report = run_experiment(
            root,
            [dataset_id],
            [int(b * 100) for b in request.budgets],
            timing_model_id=part["timing_model_id"],
            seeds=request.forecast_seeds,
            scenario_count=request.scenario_count,
            common_shock_weights=request.common_shock_weights,
            timing_bias_minutes=request.timing_bias_minutes,
            cost_multipliers=request.cost_multipliers,
            checkpoint=part,
            progress=report_progress,
        )
        part["research_report_id"] = report["experiment_id"]
        data = json.loads((Path(report["directory"]) / "report.json").read_text())
        rows.extend(data["comparisons"])
        progress("Saved dataset study", outputs)
    from t1fx.research_diagnostics import timing_sensitivity

    progress("Checking timing sensitivity", outputs)
    record = {
        "kind": "study",
        "configuration": request.model_dump(mode="json"),
        "protocol_checks": counts["protocol_checks"],
        "comparisons": rows,
        "uncertainty": policy_uncertainty(rows),
        "pairwise_comparisons": pairwise_policy_comparisons(rows),
        "model_evaluation": evaluations,
        "timing_sensitivity": timing_sensitivity(root, rows),
        "dataset_manifests": provenance,
        "code_hash": _code_hash(),
        "reference_runs": sorted({r["run_id"] for r in rows}),
        "environment": RunStore(root).manifest(rows[0]["run_id"])["environment"],
        "limitations": [
            "Synthetic data; intervals describe generator episodes, not real-market performance.",
            "Timing repeats are averaged before episode resampling.",
            "Model fitting, tuning and calibration exclude all held-out test episodes.",
            "Different datasets may encode different assumptions; interpret pooled estimates accordingly.",
        ],
    }
    store = RunStore(Path(root) / "studies")
    outputs["study_id"] = store.publish(
        {"study.json": record},
        {"kind": "research-study", "configuration_hash": digest(record["configuration"])},
    )
    return {"stage": "Completed", "outputs": outputs}


def export_study(root, record_id, format):
    record = RunStore(Path(root) / "studies").read(record_id, "study.json")
    return canonical_bytes(record) if format == "json" else csv_bytes(record["comparisons"])
