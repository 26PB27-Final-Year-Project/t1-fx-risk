"""Training-only empirical FX receipt forecasts and coherent arrival scenarios.

Unresolved training receipts retain mass at no arrival. This is a conservative
empirical fallback, not a calibrated classifier or an estimate of causal risk.
"""

import json
import os
import random
import re
import tempfile
from bisect import bisect_right
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

from pydantic import AwareDatetime, Field, PrivateAttr, model_validator

from t1fx.domain import Contract, FXLeg
from t1fx.storage import ArtifactError, canonical_bytes, digest

METHOD = "empirical-route-survival-v1"
CALIBRATED_METHOD = "calibrated-route-timing-v1"
FITTED_DEPENDENCE_METHOD = "fitted-timing-dependence-v1"
METHODS = {METHOD, CALIBRATED_METHOD, FITTED_DEPENDENCE_METHOD}


def timestamp(value):
    return datetime.fromisoformat(value)


class TimingModel(Contract):
    method: str = METHOD
    dataset_id: str
    trained_through: AwareDatetime
    # Route is the observable sell/buy pair; no hidden generator attributes.
    delays_seconds: dict[str, tuple[float | None, ...]]
    training_count: int = Field(gt=0)
    calibration_bins: tuple[tuple[float, float, float], ...] = ()
    fitted_common_shock_weight: float | None = Field(default=None, ge=0, le=1)
    _route_cache: dict[str, tuple[tuple[float | None, ...], tuple[float, ...], int]] = PrivateAttr(
        default_factory=dict
    )

    @model_validator(mode="after")
    def valid_support(self):
        if (
            not self.delays_seconds
            or any(not values for values in self.delays_seconds.values())
            or sum(map(len, self.delays_seconds.values())) != self.training_count
        ):
            raise ValueError("Timing training count must match nonempty route distributions")
        if self.method == FITTED_DEPENDENCE_METHOD and self.fitted_common_shock_weight is None:
            raise ValueError("Fitted timing dependence model requires fitted_common_shock_weight")
        return self

    def _validate_inference(self, leg: FXLeg, as_of: datetime) -> str:
        if self.method not in METHODS:
            raise ValueError("Unsupported timing model method")
        if as_of.tzinfo is None or as_of <= self.trained_through:
            raise ValueError("Timing inference must follow training-label maturity")
        if leg.booked_at > as_of or leg.available_at > as_of:
            raise ValueError("Future FX contracts are not observable")
        route = f"{leg.sell_currency}/{leg.bucket.currency}"
        if route not in self.delays_seconds:
            raise ValueError(f"Timing model has no training observations for route {route}")
        return route

    def _route_delays(self, route: str) -> tuple[tuple[float, ...], int]:
        raw = self.delays_seconds[route]
        cached = self._route_cache.get(route)
        # Recompute if delays_seconds was replaced on a shallow model_copy.
        if cached is not None and cached[0] is raw:
            return cached[1], cached[2]
        finite = tuple(sorted(d for d in raw if d is not None))
        none_count = len(raw) - len(finite)
        self._route_cache[route] = (raw, finite, none_count)
        return finite, none_count

    @staticmethod
    def _cutoff_index(
        finite: tuple[float, ...], expected_credit_at: datetime, cutoff: datetime, lo: int = 0
    ) -> int:
        n = len(finite)
        approx = (cutoff - expected_credit_at).total_seconds() - 2e-6
        idx = bisect_right(finite, approx, lo=lo)
        while idx < n and expected_credit_at + timedelta(seconds=finite[idx]) <= cutoff:
            idx += 1
        return idx

    def support(self, leg: FXLeg, as_of: datetime):
        route = self._validate_inference(leg, as_of)
        finite, none_count = self._route_delays(route)
        idx = self._cutoff_index(finite, leg.expected_credit_at, as_of)
        # An unposted receipt is conditioned on survival through decision time.
        # Outside empirical support, never invent a certain near-term receipt.
        arrivals = [leg.expected_credit_at + timedelta(seconds=d) for d in finite[idx:]]
        if none_count:
            arrivals.extend([None] * none_count)
        return arrivals or [None]

    def late_probability(self, leg: FXLeg, as_of: datetime, target: datetime) -> float:
        route = self._validate_inference(leg, as_of)
        finite, none_count = self._route_delays(route)
        n = len(finite)
        idx_as_of = self._cutoff_index(finite, leg.expected_credit_at, as_of)
        total = (n - idx_as_of) + none_count
        if total == 0 or target <= as_of:
            raw = 1.0
        else:
            idx_target = self._cutoff_index(finite, leg.expected_credit_at, target, lo=idx_as_of)
            raw = ((n - idx_target) + none_count) / total
        if self.method not in (CALIBRATED_METHOD, FITTED_DEPENDENCE_METHOD):
            return raw
        for lower, upper, observed in self.calibration_bins:
            if lower <= raw <= upper:
                return observed
        return raw


def publish_model(root: Path, model: TimingModel, metrics: dict) -> str:
    payload = {"model": model.model_dump(mode="json"), "metrics": metrics}
    model_id = f"timing-{digest(payload)[:20]}"
    directory = root / "timing_models"
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / f"{model_id}.json"
    fd, temporary = tempfile.mkstemp(prefix=".staging-", dir=directory)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(canonical_bytes(payload))
        try:
            os.link(temporary, target)
        except FileExistsError:
            load_model(root, model_id)
    finally:
        os.unlink(temporary)
    return model_id


def load_model(root: Path, model_id: str):
    if re.fullmatch(r"timing-[0-9a-f]{20}", model_id) is None:
        raise ArtifactError("Invalid timing model ID")
    try:
        payload = json.loads((root / "timing_models" / f"{model_id}.json").read_text())
        if f"timing-{digest(payload)[:20]}" != model_id:
            raise ValueError("Timing model checksum mismatch")
        model = TimingModel.model_validate(payload["model"])
        if model.method not in METHODS:
            raise ValueError("Unsupported timing model method")
        return model, payload["metrics"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ArtifactError(f"Timing model unavailable: {exc}") from exc


def train_timing(root: Path, dataset_id: str, *, method: str = METHOD):
    from t1fx.datasets import validate_dataset

    manifest = validate_dataset(root, dataset_id, reuse_verified=True)
    directory = root / "datasets" / dataset_id

    def rows(name):
        return json.loads((directory / manifest["tables"][name]["json"]).read_text())

    legs, events, outcomes = rows("fx_legs"), rows("events"), rows("outcomes")
    credits = {row["fx_leg_id"]: row for row in events if row["event_type"] == "FX_CREDITED"}
    training = [leg for leg in legs if leg["split"] == "train"]
    maturity = max(
        timestamp(row["outcome_known_at"]) for row in outcomes if row["split"] == "train"
    )
    delays = {}
    for leg in training:
        credit = credits.get(leg["fx_leg_id"])
        if credit and timestamp(credit["available_at"]) > maturity:
            raise ValueError("Training FX label is not mature")
        delay = (
            (
                timestamp(credit["available_at"]) - timestamp(leg["expected_credit_at"])
            ).total_seconds()
            if credit
            else None
        )
        delays.setdefault(f"{leg['sell_currency']}/{leg['currency']}", []).append(delay)
    if method not in METHODS:
        raise ValueError("Unsupported timing model method")
    calibration_bins = ()
    fitted_weight = None
    dependence_fit = None
    route_late_prob = {
        route: sum(d is None or d > 0 for d in route_delays) / len(route_delays)
        for route, route_delays in delays.items()
    }
    if method in (CALIBRATED_METHOD, FITTED_DEPENDENCE_METHOD):
        calibration = [leg for leg in legs if leg["split"] == "calibration"]
        bin_sums = [0] * 10
        bin_counts = [0] * 10
        for row in calibration:
            route = f"{row['sell_currency']}/{row['currency']}"
            probability = route_late_prob.get(route)
            if probability is None:
                continue
            target = timestamp(row["expected_credit_at"])
            credit = credits.get(row["fx_leg_id"])
            label = int(credit is None or timestamp(credit["available_at"]) > target)
            idx = min(int(probability * 10), 9)
            bin_sums[idx] += label
            bin_counts[idx] += 1
        calibration_bins = tuple(
            (index / 10, (index + 1) / 10, bin_sums[index] / bin_counts[index])
            for index in range(10)
            if bin_counts[index]
        )
    if method == FITTED_DEPENDENCE_METHOD:
        train_by_scenario = {}
        for leg in training:
            route = f"{leg['sell_currency']}/{leg['currency']}"
            credit = credits.get(leg["fx_leg_id"])
            is_late = int(
                credit is None
                or timestamp(credit["available_at"]) > timestamp(leg["expected_credit_at"])
            )
            train_by_scenario.setdefault(leg["scenario_id"], []).append(
                (is_late, route_late_prob[route])
            )
        cov_sum, max_cov_sum = 0.0, 0.0
        for group in train_by_scenario.values():
            m = len(group)
            if m < 2:
                continue
            sum_d = 0.0
            sum_d2 = 0.0
            ps = []
            for yi, pi in group:
                d = yi - pi
                sum_d += d
                sum_d2 += d * d
                ps.append(pi)
            cov_sum += 0.5 * (sum_d * sum_d - sum_d2)
            ps.sort()
            sum_p = 0.0
            sum_p2 = 0.0
            min_sum = 0.0
            for idx, p in enumerate(ps):
                min_sum += p * (m - 1 - idx)
                sum_p += p
                sum_p2 += p * p
            max_cov_sum += min_sum - 0.5 * (sum_p * sum_p - sum_p2)
        raw_weight = max(0.0, min(1.0, cov_sum / max_cov_sum)) if max_cov_sum > 0 else 0.5
        cal_groups = {}
        for row in [leg for leg in legs if leg["split"] == "calibration"]:
            route = f"{row['sell_currency']}/{row['currency']}"
            if route not in route_late_prob:
                continue
            credit = credits.get(row["fx_leg_id"])
            is_late = int(
                credit is None
                or timestamp(credit["available_at"]) > timestamp(row["expected_credit_at"])
            )
            cal_groups.setdefault(
                (row["scenario_id"], row["cash_pool_id"], row["currency"]), []
            ).append((is_late, route_late_prob[route]))
        multi_groups = [group for group in cal_groups.values() if len(group) >= 2]
        candidates = sorted(
            {0.0, 0.1, 0.2, 0.25, 0.3, 0.4, 0.5, 0.6, 0.7, 0.75, 0.8, 0.9, 1.0, round(raw_weight, 4)}
        )
        if multi_groups:
            def cal_score(weight):
                total = 0.0
                for group in multi_groups:
                    y_joint = int(any(y for y, _ in group))
                    p_shared = max(p for _, p in group)
                    p_indep = 1.0
                    for _, p in group:
                        p_indep *= 1.0 - p
                    p_indep = 1.0 - p_indep
                    pred = weight * p_shared + (1.0 - weight) * p_indep
                    total += (pred - y_joint) ** 2
                return total / len(multi_groups)

            fitted_weight = min(
                candidates,
                key=lambda w: (cal_score(w) + 1e-6 * (w - raw_weight) ** 2, w),
            )
            cal_brier = cal_score(fitted_weight)
        else:
            fitted_weight = round(raw_weight, 4)
            cal_brier = None
        dependence_fit = {
            "method": "train_pair_covariance_calibrated_on_calibration",
            "train_raw_weight": raw_weight,
            "calibrated_weight": fitted_weight,
            "calibration_groups": len(multi_groups),
            "calibration_joint_brier": cal_brier,
            "used_test_split": False,
        }
    model = TimingModel(
        method=method,
        dataset_id=dataset_id,
        trained_through=maturity,
        delays_seconds=delays,
        training_count=len(training),
        calibration_bins=calibration_bins,
        fitted_common_shock_weight=fitted_weight,
    )
    # Freeze before evaluating on the untouched chronological test partition.
    test_legs = {leg["fx_leg_id"]: leg for leg in legs if leg["split"] == "test"}
    bucket_legs = {}
    for leg_id, row in test_legs.items():
        bucket_legs.setdefault(
            (row["scenario_id"], row["cash_pool_id"], row["currency"]), []
        ).append(leg_id)
    predictions = []
    seen = set()
    for snapshot in rows("snapshots"):
        if snapshot["split"] != "test":
            continue
        bucket_key = (snapshot["scenario_id"], snapshot["cash_pool_id"], snapshot["currency"])
        for leg_id in bucket_legs.get(bucket_key, ()):
            key = (leg_id, snapshot["as_of"], snapshot["horizon_at"])
            if key in seen or leg_id not in test_legs:
                continue
            seen.add(key)
            row = test_legs[leg_id]
            leg = leg_from_row(row)
            as_of, target = timestamp(snapshot["as_of"]), timestamp(snapshot["horizon_at"])
            credit = credits.get(leg_id)
            if (
                max(leg.booked_at, leg.available_at) > as_of
                or target <= as_of
                or (credit and timestamp(credit["available_at"]) <= as_of)
            ):
                continue
            probability = model.late_probability(leg, as_of, target)
            label = int(credit is None or timestamp(credit["available_at"]) > target)
            predictions.append(
                {
                    "fx_leg_id": leg_id,
                    "as_of": as_of.isoformat(),
                    "target_at": target.isoformat(),
                    "probability": probability,
                    "label": label,
                }
            )
    bins: list[list[dict]] = [[] for _ in range(10)]
    for row in predictions:
        bins[min(int(row["probability"] * 10), 9)].append(row)
    reliability = [
        {
            "lower": index / 10,
            "upper": (index + 1) / 10,
            "count": len(group),
            "mean_probability": (
                sum(r["probability"] for r in group) / len(group) if group else None
            ),
            "late_frequency": (sum(r["label"] for r in group) / len(group) if group else None),
        }
        for index, group in enumerate(bins)
    ]
    metrics = {
        "split": "test",
        "reliability_bins": reliability,
        "target": "receipt_observable_after_target",
        "count": len(predictions),
        "brier_score": (
            sum((row["probability"] - row["label"]) ** 2 for row in predictions) / len(predictions)
            if predictions
            else None
        ),
        "unresolved_training_receipts": sum(
            delay is None for ds in delays.values() for delay in ds
        ),
        "classification": (
            "synthetic_fitted_timing_dependence"
            if method == FITTED_DEPENDENCE_METHOD
            else (
                "synthetic_calibrated_route_probability"
                if method == CALIBRATED_METHOD
                else "synthetic_empirical_fallback"
            )
        ),
        "dependence_fit": dependence_fit,
        "predictions": predictions,
    }
    model_id = publish_model(root, model, metrics)
    return {
        "timing_model_id": model_id,
        "dataset_id": dataset_id,
        "training_count": model.training_count,
        "metrics": metrics,
    }


def leg_from_row(row):
    fields = {
        key: row[key]
        for key in (
            "fx_leg_id",
            "buy_amount_minor",
            "sell_currency",
            "sell_amount_minor",
            "funding_source_id",
            "booked_at",
            "available_at",
            "expected_credit_at",
        )
    }
    return FXLeg(
        **fields, bucket={"cash_pool_id": row["cash_pool_id"], "currency": row["currency"]}
    )


def forecast_arrivals(
    model, legs, credited_ids, as_of, targets, seed=42, count=200, common_shock_weight: float | None = 0.5
):
    """Mixture of shared and independent quantiles preserves each route marginal.

    Explicit common_shock_weight values (such as 0, 0.5, 1) are declared stress strata.
    Passing common_shock_weight=None uses the timing bundle's fitted dependence weight.
    Each leg gets exactly one arrival per scenario, shared across all deadlines.
    """
    if common_shock_weight is None:
        if model.fitted_common_shock_weight is None:
            raise ValueError("Timing model has no fitted common-shock weight")
        effective_weight = model.fitted_common_shock_weight
        correlation_classification = "fitted_and_calibrated_quantile_mixture"
    else:
        effective_weight = common_shock_weight
        correlation_classification = "assumed_quantile_mixture"
    if not 1 <= count <= 10000 or not 0 <= effective_weight <= 1:
        raise ValueError("Use 1–10000 scenarios and a common-shock weight between zero and one")
    if as_of.tzinfo is None or as_of <= model.trained_through:
        raise ValueError("Timing inference must follow training-label maturity")
    if len({leg.fx_leg_id for leg in legs}) != len(legs):
        raise ValueError("Duplicate FX forecast would double-count a receipt")
    pending = sorted(
        (leg for leg in legs if leg.fx_leg_id not in credited_ids), key=lambda leg: leg.fx_leg_id
    )
    supports = {leg.fx_leg_id: model.support(leg, as_of) for leg in pending}
    rng = random.Random(seed)
    draws = []
    for _ in range(count):
        shared, common = rng.random(), rng.random() < effective_weight
        draws.append(
            {
                leg_id: support[
                    min(int((shared if common else rng.random()) * len(support)), len(support) - 1)
                ]
                for leg_id, support in supports.items()
            }
        )
    predictions = []
    for leg in pending:
        support = supports[leg.fx_leg_id]
        for target in sorted(set(targets.get(leg.bucket, ()))):
            p = model.late_probability(leg, as_of, target)
            observed = (
                sum(draw[leg.fx_leg_id] is None or draw[leg.fx_leg_id] > target for draw in draws)
                / count
            )
            predictions.append(
                {
                    "fx_leg_id": leg.fx_leg_id,
                    "as_of": as_of.isoformat(),
                    "credit_target_at": target.isoformat(),
                    "p_credit_after_target": p,
                    "sampled_late_frequency": observed,
                    "absolute_sampling_error": abs(observed - p),
                    "support_count": len(support),
                }
            )
    # Decimal residual makes weights sum to exactly one for arbitrary counts.
    unit = (Decimal(1) / count).quantize(Decimal("0.000000000000000001"))
    weights = (unit,) * (count - 1) + (Decimal(1) - unit * (count - 1),)
    return (
        draws,
        weights,
        {
            "method": model.method,
            "seed": seed,
            "scenario_count": count,
            "common_shock_weight": effective_weight,
            "correlation_classification": correlation_classification,
            "predictions": predictions,
            "arrivals": [
                {key: value.isoformat() if value else None for key, value in draw.items()}
                for draw in draws
            ],
        },
    )
