"""Evaluate a frozen risk model on a compatible saved dataset's test partition."""

import json

import numpy as np

from t1fx.datasets import validate_dataset
from t1fx.model_metrics import clustered_intervals, evaluate
from t1fx.models import RiskModel
from t1fx.storage import digest


def evaluate_cohort(root, dataset_id, model_id):
    manifest = validate_dataset(root, dataset_id, reuse_verified=True)
    directory = root / "datasets" / dataset_id

    def table(name):
        return json.loads((directory / manifest["tables"][name]["json"]).read_text())

    trades = {t["trade_id"]: t for t in table("trades")}
    labels = {o["trade_id"]: o["missed_contractual_deadline"] for o in table("outcomes")}
    rows = [r for r in table("snapshots") if r["split"] == "test"]
    model = RiskModel(root, model_id)
    before = digest(model.artifacts)
    predictions = model.predict(rows, trades)
    y = np.asarray([labels[r["trade_id"]] for r in rows], dtype=int)
    metrics = {}
    for name, field in (("xgboost", "p_fail_any"), ("logistic", "logistic_p_fail_any")):
        p = np.asarray([r[field] for r in predictions])
        metrics[name] = evaluate(rows, y, p, trades)
        metrics[name]["intervals"] = clustered_intervals(rows, y, p)
    if digest(model.artifacts) != before:
        raise ValueError("Frozen model changed during cohort evaluation")
    return {
        "dataset_id": dataset_id,
        "model_id": model_id,
        "frozen_model_hash": before,
        "dataset_identity": manifest["identity"],
        "partition": "test",
        "metrics": metrics,
        "limitations": [
            "Synthetic held-out cohort; no refitting or threshold selection.",
            "Counterparty identity retains the source seed namespace; use separate evaluation for external identities.",
        ],
    }
