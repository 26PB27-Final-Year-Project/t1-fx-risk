"""Versioned, observable features shared by training and saved-model inference."""

import math
from bisect import bisect_left
from collections import Counter, defaultdict
from datetime import datetime

import numpy as np

from t1fx.domain import Snapshot
from t1fx.storage import digest

STAGES = ("EXECUTED", "ALLOCATED", "CONFIRMED", "AFFIRMED", "INSTRUCTED")
SSI = ("UNKNOWN", "MISMATCH", "VALID")
FEATURES = (
    "log_notional_settlement",
    "log_remaining_settlement",
    "cash_coverage",
    "minutes_to_affirmation",
    "minutes_to_deadline",
    "observed_settled",
    *(f"instruction_{stage.lower()}" for stage in STAGES),
    *(f"ssi_{state.lower()}" for state in SSI),
    "counterparty_fail_rate",
    "log_counterparty_count",
    "counterparty_cold_start",
)
FEATURE_SCHEMA = {
    "version": "risk-features-v2",
    "columns": list(FEATURES),
    "currency": "USD or EUR settlement major units",
    "reference_policy_id": "fixed-0",
    "units": [
        "log1p_settlement",
        "log1p_settlement",
        "ratio_clipped_0_10",
        "minutes",
        "minutes",
        *(["indicator"] * 9),
        "probability",
        "log1p_count",
        "indicator",
    ],
    "history": "Training-cohort outcomes known strictly before as_of; 10 prior observations; cold prior 0.5.",
    "categorical_mappings": {"instruction_state": list(STAGES), "ssi_status": list(SSI)},
}
FEATURE_HASH = digest(FEATURE_SCHEMA)


def timestamp(value):
    result = datetime.fromisoformat(value) if isinstance(value, str) else value
    if result.tzinfo is None:
        raise ValueError("Feature timestamps must be timezone-aware")
    return result


def as_snapshot(row):
    keys = set(Snapshot.model_fields) - {"bucket"}
    data = {key: value for key, value in row.items() if key in keys}
    data["bucket"] = row.get(
        "bucket", {"cash_pool_id": row.get("cash_pool_id"), "currency": row.get("currency")}
    )
    return Snapshot.model_validate(data)


class HistoryIndex:
    """Prefix counts over dated outcomes; lookup never includes equal/future timestamps."""

    def __init__(self, history):
        groups = defaultdict(list)
        for item in history:
            at = timestamp(item["known_at"])
            failed = item["failed"]
            if type(failed) not in (bool, int) or failed not in (0, 1):
                raise ValueError("History outcomes must be binary")
            for key in (
                ("all",),
                ("cp", item["counterparty_id"]),
                ("trade", item["trade_id"]),
                ("cp_trade", item["counterparty_id"], item["trade_id"]),
            ):
                groups[key].append((at, failed))
        self.groups = {}
        for key, entries in groups.items():
            entries.sort(key=lambda item: item[0])
            prefix = [0]
            for _, failed in entries:
                prefix.append(prefix[-1] + failed)
            self.groups[key] = ([at for at, _ in entries], prefix)

    def before(self, key, as_of):
        entry = self.groups.get(key)
        if entry is None:
            return 0, 0
        times, prefix = entry
        count = bisect_left(times, as_of)
        return count, prefix[count]

    def features(self, trade_id, counterparty_id, as_of):
        count, failed = self.before(("all",), as_of)
        own_count, own_failed = self.before(("trade", trade_id), as_of)
        count, failed = count - own_count, failed - own_failed
        prior = failed / count if count else 0.5
        cp_count, cp_failed = self.before(("cp", counterparty_id), as_of)
        own_count, own_failed = self.before(("cp_trade", counterparty_id, trade_id), as_of)
        cp_count, cp_failed = cp_count - own_count, cp_failed - own_failed
        return (cp_failed + 10 * prior) / (cp_count + 10), cp_count


def _timestamp_cached(value, cache: dict[str, datetime] | None) -> datetime:
    if isinstance(value, str):
        if cache is not None:
            cached = cache.get(value)
            if cached is not None:
                return cached
        result = datetime.fromisoformat(value)
        if result.tzinfo is None:
            raise ValueError("Feature timestamps must be timezone-aware")
        if cache is not None and len(cache) < 8192:
            cache[value] = result
        return result
    if value.tzinfo is None:
        raise ValueError("Feature timestamps must be timezone-aware")
    return value


def _extract_feature_row(row, trade, index: HistoryIndex, ts_cache: dict[str, datetime] | None):
    """History is never derived from future outcomes or simulation-truth columns."""
    bucket = row.get("bucket")
    if isinstance(bucket, dict):
        snap_pool = bucket.get("cash_pool_id")
        snap_currency = bucket.get("currency")
    else:
        snap_pool = row.get("cash_pool_id")
        snap_currency = row.get("currency")
    currency = trade.get("currency", trade.get("bucket", {}).get("currency"))
    if currency not in ("USD", "EUR") or snap_currency != currency:
        raise ValueError(
            "Risk model supports USD or EUR settlement with matching trade and snapshot currencies"
        )
    if row.get("reference_policy_id") != "fixed-0":
        raise ValueError("Risk model requires fixed-0 reference-policy snapshots")
    trade_id = row.get("trade_id")
    if not isinstance(trade_id, str) or trade_id != trade["trade_id"]:
        raise ValueError("Snapshot/trade identity mismatch")
    pool = trade.get("cash_pool_id", trade.get("bucket", {}).get("cash_pool_id"))
    if not isinstance(snap_pool, str) or not snap_pool or snap_pool != pool:
        raise ValueError("Snapshot disagrees with the trade contract")
    as_of = _timestamp_cached(row["as_of"], ts_cache)
    horizon_at = _timestamp_cached(row["horizon_at"], ts_cache)
    if (
        horizon_at != _timestamp_cached(trade["contractual_deadline_at"], ts_cache)
        or _timestamp_cached(trade["executed_at"], ts_cache) > as_of
    ):
        raise ValueError("Snapshot disagrees with the trade contract")
    if not _timestamp_cached(trade["available_at"], ts_cache) <= as_of < horizon_at:
        raise ValueError("Trade is unavailable or snapshot is beyond the supported horizon")
    instruction_state = row["instruction_state"]
    ssi_status = row["ssi_status"]
    if instruction_state not in STAGES or ssi_status not in SSI:
        raise ValueError("Unsupported observable lifecycle state")
    remaining = row["remaining_obligation_minor"]
    pool_usable = row["pool_usable_minor"]
    observed_settled = row["observed_settled"]
    if (
        type(remaining) is not int
        or remaining < 0
        or type(pool_usable) is not int
        or type(observed_settled) is not bool
    ):
        as_snapshot(row)  # Trigger strict Snapshot contract validation errors.
    minutes_aff = row["minutes_to_affirmation_cutoff"]
    minutes_ddl = row["minutes_to_settlement_deadline"]
    if type(minutes_aff) not in (int, float) or type(minutes_ddl) not in (int, float):
        as_snapshot(row)
    rate, cp_count = index.features(trade_id, trade["counterparty_id"], as_of)
    amount = trade["settlement_amount_minor"]
    if type(amount) is not int or amount <= 0:
        raise ValueError("Trade notional must be positive integer minor units")

    values = [
        math.log1p(amount / 100),
        math.log1p(remaining / 100),
        min(10, max(0, pool_usable / max(1, remaining))),
        float(minutes_aff),
        float(minutes_ddl),
        float(observed_settled),
        *(float(instruction_state == stage) for stage in STAGES),
        *(float(ssi_status == state) for state in SSI),
        rate,
        math.log1p(cp_count),
        float(not cp_count),
    ]
    if not all(math.isfinite(value) for value in values):
        raise ValueError("Nonfinite model feature")
    return values


def feature_row(row, trade, history):
    """History is never derived from future outcomes or simulation-truth columns."""
    index = history if isinstance(history, HistoryIndex) else HistoryIndex(history)
    return _extract_feature_row(row, trade, index, None)


def matrix(rows, trades, history):
    index = HistoryIndex(history)
    ts_cache: dict[str, datetime] = {}
    return np.asarray(
        [_extract_feature_row(row, trades[row["trade_id"]], index, ts_cache) for row in rows],
        dtype=np.float64,
    ).reshape((-1, len(FEATURES)))


def snapshot_weights(rows):
    counts = Counter(row["trade_id"] for row in rows)
    return np.asarray([1 / counts[row["trade_id"]] for row in rows])


def rule_scores(rows):
    ts_cache: dict[str, datetime] = {}
    scores = []
    for row in rows:
        observed_settled = row["observed_settled"]
        as_of = _timestamp_cached(row["as_of"], ts_cache)
        horizon_at = _timestamp_cached(row["horizon_at"], ts_cache)
        if observed_settled or as_of >= horizon_at:
            scores.append(0.0)
            continue
        score = 0
        if row["pool_usable_minor"] < row["remaining_obligation_minor"]:
            score += 35
        if row["instruction_state"] != "INSTRUCTED":
            score += 30
        if row["ssi_status"] != "VALID":
            score += 30
        if score and row["minutes_to_settlement_deadline"] <= 120:
            score += 5
        scores.append(min(100, score) / 100)
    return np.asarray(scores)


def fit_preprocessing(x, weights):
    mean = np.average(x, axis=0, weights=weights)
    scale = np.sqrt(np.average((x - mean) ** 2, axis=0, weights=weights))
    scale[scale < 1e-12] = 1
    return {"feature_schema_hash": FEATURE_HASH, "mean": mean.tolist(), "scale": scale.tolist()}


def transform(x, preprocessing):
    if preprocessing["feature_schema_hash"] != FEATURE_HASH:
        raise ValueError("Incompatible feature schema")
    mean, scale = np.asarray(preprocessing["mean"]), np.asarray(preprocessing["scale"])
    if mean.shape != (len(FEATURES),) or scale.shape != mean.shape or np.any(scale <= 0):
        raise ValueError("Invalid preprocessing dimensions or scale")
    if not np.all(np.isfinite(mean)) or not np.all(np.isfinite(scale)):
        raise ValueError("Nonfinite preprocessing")
    return (x - mean) / scale
