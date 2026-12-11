"""Predeclared feature-group ablations, isolated from deployable model selection."""

import json

from t1fx.datasets import validate_dataset
from t1fx.features import FEATURES, fit_preprocessing, matrix, snapshot_weights, transform
from t1fx.model_metrics import evaluate
from t1fx.models import calibrated, xgboost_module
from t1fx.storage import RunStore, digest
from t1fx.training import fit_candidates, fit_sigmoid, prepare

GROUPS = {
    "without_cash": ("cash_coverage",),
    "without_counterparty_history": (
        "counterparty_fail_rate",
        "log_counterparty_count",
        "counterparty_cold_start",
    ),
    "without_lifecycle": tuple(f for f in FEATURES if f.startswith(("instruction_", "ssi_"))),
}


def run_ablations(root, dataset_id):
    manifest = validate_dataset(root, dataset_id, reuse_verified=True)
    directory = root / "datasets" / dataset_id
    tables = {
        name: json.loads((directory / manifest["tables"][name]["json"]).read_text())
        for name in ("trades", "snapshots", "outcomes")
    }
    trades, rows, labels, history, _ = prepare(tables)
    weights = {split: snapshot_weights(part) for split, part in rows.items()}
    raw = {split: matrix(part, trades, history) for split, part in rows.items()}
    preprocessing = fit_preprocessing(raw["train"], weights["train"])
    normalized = {split: transform(value, preprocessing) for split, value in raw.items()}
    xgb = xgboost_module()
    reports = {}
    for name, excluded in {"all_features": (), **GROUPS}.items():
        x = {split: value.copy() for split, value in normalized.items()}
        indices = [FEATURES.index(feature) for feature in excluded]
        for value in x.values():
            value[:, indices] = 0
        _, best, candidates = fit_candidates(
            x["train"],
            labels["train"],
            weights["train"],
            x["tuning"],
            labels["tuning"],
            weights["tuning"],
        )
        booster = best[1]
        calibration = fit_sigmoid(
            booster.predict(
                xgb.DMatrix(x["calibration"], feature_names=list(FEATURES), nthread=1),
                output_margin=True,
            ),
            labels["calibration"],
            weights["calibration"],
        )
        frozen = digest(
            {
                "booster": json.loads(booster.save_raw(raw_format="json").decode()),
                "calibration": calibration,
            }
        )
        predictions = calibrated(
            booster.predict(
                xgb.DMatrix(x["test"], feature_names=list(FEATURES), nthread=1), output_margin=True
            ),
            calibration,
        )
        reports[name] = {
            "excluded_features": list(excluded),
            "selected_candidate": best[2],
            "tuning_candidates": candidates,
            "fitted_hash": frozen,
            "test_metrics": evaluate(rows["test"], labels["test"], predictions, trades),
        }
    record = {
        "dataset_id": dataset_id,
        "groups": reports,
        "preprocessing": preprocessing,
        "selection": "Candidates selected on tuning only; calibration is separate; no test-based model selection.",
        "method": "Excluded normalized features held constant in every partition; models refitted independently.",
        "limitations": "Synthetic diagnostic; feature removal is not a causal intervention.",
    }
    return RunStore(root / "ablations").publish(
        {"ablation.json": record}, {"kind": "feature-ablation"}
    )
