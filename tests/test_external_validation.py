from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from t1fx.cohort_evaluation import evaluate_cohort
from t1fx.datasets import generate_release
from t1fx.external_validation import ExternalEvaluation, evaluate_external, example_from_dataset
from t1fx.generation import load_config
from t1fx.models import ModelStore, ModelUnavailable
from t1fx.storage import RunStore, digest
from t1fx.training import train_model


@pytest.fixture(scope="module")
def source(tmp_path_factory):
    root = tmp_path_factory.mktemp("external")
    dataset = generate_release(load_config(Path("configs/generation/smoke.json")), root, "json")[
        "dataset_id"
    ]
    model = train_model(root, dataset)["model_id"]
    return root, dataset, model


def test_frozen_external_evaluation_and_provenance(source, monkeypatch):
    root, dataset, model = source
    payload = example_from_dataset(root, dataset)
    assert payload.origin == "synthetic_example"
    frozen = digest(ModelStore(root).read(model))

    def forbidden(*args, **kwargs):
        pytest.fail("External validation must not train or calibrate")

    monkeypatch.setattr("t1fx.training.train_model", forbidden)
    at = max(t.outcome_known_at for t in payload.trades)
    result = evaluate_external(root, model, payload, evaluated_at=at)
    report = result["report"]
    assert report["origin"] == "synthetic_example"
    assert report["independently_verified_source"] is False
    assert report["trade_count"] == len(payload.trades)
    assert report["metrics"]["brier"] >= 0
    assert report["frozen_model_hash"] == frozen == digest(ModelStore(root).read(model))
    predictions = RunStore(root / "external_validations").read(
        result["validation_id"], "predictions.json"
    )
    assert all(p["trade_id"].startswith("external:example:") for p in predictions)
    assert evaluate_external(root, model, payload, evaluated_at=at) == result
    # In-domain frozen evaluation reproduces the original test metrics without refitting.
    cohort = evaluate_cohort(root, dataset, model)
    assert cohort["metrics"]["xgboost"]["brier"] == pytest.approx(
        ModelStore(root).read(model)["metrics.json"]["xgboost"]["brier"]
    )


def test_external_rejects_unmatured_and_training_period_data(source):
    root, dataset, model = source
    payload = example_from_dataset(root, dataset)
    with pytest.raises(ValueError, match="matured"):
        evaluate_external(root, model, payload, evaluated_at=payload.trades[0].trade.executed_at)
    training = ModelStore(root).read(model)["training_manifest.json"]
    known = datetime.fromisoformat(training["partitions"]["calibration"]["last_label_known_at"])
    original = payload.trades[0]
    shift = original.observations[0].as_of - known + timedelta(days=1)
    data = payload.model_dump()
    data["trades"] = [deepcopy(data["trades"][0])]
    trade = data["trades"][0]
    for key in (
        "executed_at",
        "available_at",
        "affirmation_cutoff_at",
        "settlement_open_at",
        "contractual_deadline_at",
    ):
        trade["trade"][key] -= shift
    for observation in trade["observations"]:
        observation["as_of"] -= shift
    trade["outcome_known_at"] -= shift
    if trade["settled_at"]:
        trade["settled_at"] -= shift
    historical = ExternalEvaluation.model_validate(data)
    with pytest.raises(ModelUnavailable, match="calibration"):
        evaluate_external(root, model, historical)


def test_external_contract_rejects_label_mismatch_future_features_and_wrong_policy(source):
    root, dataset, _ = source
    example = example_from_dataset(root, dataset).model_dump()
    for update in (
        {"reference_policy_id": "fixed-1"},
        {"zero_extra_reserve_confirmed": False},
        {"zero_extra_reserve_confirmed": 1},
        {"observation_timestamps_confirmed": "true"},
        {"origin": "verified_bank_data"},
    ):
        with pytest.raises(ValueError):
            ExternalEvaluation.model_validate(example | update)
    forged = deepcopy(example)
    forged["trades"][0]["missed_contractual_deadline"] = not forged["trades"][0][
        "missed_contractual_deadline"
    ]
    with pytest.raises(ValueError, match="label disagrees"):
        ExternalEvaluation.model_validate(forged)
    forged = deepcopy(example)
    forged["trades"][0]["observations"][0]["minutes_to_settlement_deadline"] = -100
    with pytest.raises(ValueError, match="Extra inputs"):
        ExternalEvaluation.model_validate(forged)
    with pytest.raises(ValueError, match="Duplicate trade"):
        ExternalEvaluation.model_validate(example | {"trades": [example["trades"][0]] * 2})
    forged = deepcopy(example)
    first = forged["trades"][0]
    duplicate = deepcopy(first)
    duplicate["trade"]["trade_id"] += "-other"
    duplicate["observations"][0]["pool_usable_minor"] += 1
    with pytest.raises(ValueError, match="Cash balance disagrees"):
        ExternalEvaluation.model_validate(forged | {"trades": [first, duplicate]})


def test_ood_campaign_uses_source_models_without_refitting(source, monkeypatch):
    import runpy

    from t1fx.timing import train_timing

    root, dataset, model = source
    timing = train_timing(root, dataset)["timing_model_id"]
    record = {
        "configuration": {"dataset_ids": [dataset]},
        "model_evaluation": {dataset: {"risk_model_id": model, "timing_model_id": timing}},
    }
    source_id = RunStore(root / "studies").publish({"study.json": record}, {})
    original = digest(ModelStore(root).read(model))

    def forbidden(*args, **kwargs):
        pytest.fail("Shifted cohorts must not refit models")

    monkeypatch.setattr("t1fx.training.train_model", forbidden)
    monkeypatch.setattr("t1fx.timing.train_timing", forbidden)
    script = runpy.run_path(str(Path(__file__).parents[1] / "scripts/research_ood.py"))
    incomplete = RunStore(root / "studies").publish(
        {"study.json": {"configuration": {"dataset_ids": [dataset]}, "model_evaluation": {}}}, {}
    )
    with pytest.raises(ValueError, match="completed risk and timing"):
        script["run"](root, incomplete)
    assert not (root / "research_designs" / "runs").exists()
    results = script["run"](root, source_id)
    assert set(results) == {"liquidity", "operational"}
    for family, study_id in results.items():
        study = RunStore(root / "ood_studies").read(study_id, "study.json")
        assert study["family"] == family and study["source_study"] == source_id
        assert study["model_evaluation"][0]["model_id"] == model
        assert study["model_evaluation"][0]["frozen_model_hash"] == original
        assert study["dataset_ids"] != [dataset]
        assert study["comparisons"] and len(study["reference_runs"]) == len(study["comparisons"])
        assert (root / "research_exports" / study_id / "study.csv").is_file()
    assert digest(ModelStore(root).read(model)) == original
