import csv
import json
import runpy
from copy import deepcopy
from pathlib import Path

import pytest

SCRIPT = runpy.run_path(str(Path(__file__).parents[1] / "scripts/research_stress.py"))


def test_stress_grid_reuses_source_datasets_and_separates_code_versions():
    source = {"configuration": {"dataset_ids": ["dataset-" + "a" * 20]}}
    request = SCRIPT["stress_request"](source)
    assert request.dataset_ids == source["configuration"]["dataset_ids"]
    assert request.timing_bias_minutes == [-120, 0, 120]
    assert request.cost_multipliers == [0.5, 1, 2]
    assert (
        len(request.budgets) * len(request.timing_bias_minutes) * len(request.cost_multipliers) == 9
    )
    key = SCRIPT["job_key"]
    assert key("source", request, "v1") == key("source", request, "v1")
    assert key("source", request, "v1") != key("source", request, "v2")
    assert key("source", request, "v1") != key("another", request, "v1")


def test_verified_exports_and_missing_grid_rejection(tmp_path):
    from t1fx.datasets import generate_release
    from t1fx.experiments import run_experiment
    from t1fx.generation import load_config
    from t1fx.pipeline import _code_hash
    from t1fx.storage import RunStore
    from t1fx.studies import StudyRequest
    from t1fx.timing import train_timing

    config = load_config(Path("configs/generation/smoke.json")).model_copy(
        update={"trade_count": 80, "trading_days": 4}
    )
    dataset = generate_release(config, tmp_path, "json")["dataset_id"]
    timing = train_timing(tmp_path, dataset)["timing_model_id"]
    request = StudyRequest(
        dataset_ids=[dataset],
        budgets=[15000],
        forecast_seeds=[42],
        timing_bias_minutes=[-120, 120],
        cost_multipliers=[1],
        scenario_count=5,
    )
    result = run_experiment(
        tmp_path,
        [dataset],
        [1500000],
        timing_model_id=timing,
        timing_bias_minutes=[-120, 120],
        scenario_count=5,
    )
    report = json.loads((Path(result["directory"]) / "report.json").read_text())
    record = {
        "configuration": request.model_dump(mode="json"),
        "comparisons": report["comparisons"],
        "uncertainty": report["uncertainty"],
        "reference_runs": [r["run_id"] for r in report["comparisons"]],
        "code_hash": _code_hash(),
    }
    store = RunStore(tmp_path / "studies")
    study = store.publish({"study.json": record}, {})
    verified = SCRIPT["verify_results"](tmp_path, study)
    assert verified["policy_rows"] == 10
    exports = Path(verified["exports"])
    assert json.loads((exports / "study.json").read_text()) == record
    with (exports / "study.csv").open(encoding="utf-8-sig") as stream:
        assert len(list(csv.DictReader(stream))) == 10
    assert SCRIPT["verify_results"](tmp_path, study) == verified
    assert verified["timing_sensitivity"]["all_forecasts_after_deadline_episodes"] == 1
    assert verified["timing_sensitivity"]["changed_requirements_episodes"] == 0
    for field, value, message in (
        ("failed_count", -1, "replay metrics"),
        ("failures_avoided_vs_no_reserve", 999, "no-reserve baseline"),
    ):
        forged = deepcopy(record)
        forged["comparisons"][1][field] = value
        forged_id = store.publish({"study.json": forged}, {})
        with pytest.raises(ValueError, match=message):
            SCRIPT["verify_results"](tmp_path, forged_id)
    forged = deepcopy(record)
    forged["reference_runs"] = []
    with pytest.raises(ValueError, match="run references"):
        SCRIPT["verify_results"](tmp_path, store.publish({"study.json": forged}, {}))
    forged = deepcopy(record)
    forged["configuration"]["dataset_ids"].append("dataset-" + "f" * 20)
    # Configured datasets cannot silently disappear from the report.
    with pytest.raises((FileNotFoundError, ValueError)):
        SCRIPT["verify_results"](tmp_path, store.publish({"study.json": forged}, {}))
    # A valid checksum does not prove the experiment grid is complete.
    record["comparisons"] = record["comparisons"][:-1]
    incomplete = store.publish({"study.json": record}, {})
    with pytest.raises(ValueError, match="Incomplete stress grid"):
        SCRIPT["verify_results"](tmp_path, incomplete)


def test_boundary_cohort_is_explicit_and_produces_mixed_forecasts(tmp_path, monkeypatch):
    from t1fx.datasets import generate_release
    from t1fx.experiments import run_experiment
    from t1fx.generation import load_config
    from t1fx.research_diagnostics import timing_sensitivity
    from t1fx.timing import train_timing

    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "scripts"))
    script = runpy.run_path(str(Path(__file__).parents[1] / "scripts/research_boundary.py"))
    original = load_config(Path("configs/generation/smoke.json")).model_copy(
        update={"trade_count": 160, "trading_days": 4}
    )
    original_bytes = original.model_dump_json()
    config = script["boundary_config"](original)
    assert original.model_dump_json() == original_bytes
    assert all(
        r.value_lag == 1 and r.classification == "scenario_override" for r in config.fx_routes
    )
    assert config.start_date == original.start_date and config.seed == original.seed
    assert config.opening_cash_fraction == original.opening_cash_fraction
    dataset = generate_release(config, tmp_path, "json")["dataset_id"]
    timing = train_timing(tmp_path, dataset)["timing_model_id"]
    result = run_experiment(
        tmp_path,
        [dataset],
        [1500000],
        timing_model_id=timing,
        timing_bias_minutes=[-120, 0, 120],
        scenario_count=20,
    )
    rows = json.loads((Path(result["directory"]) / "report.json").read_text())["comparisons"]
    diagnostics = timing_sensitivity(tmp_path, rows)
    assert diagnostics["synthetic_episodes"] == 1
    assert diagnostics["mixed_probability_episodes"] == 1
    assert diagnostics["changed_forecasts_episodes"] == 1
    assert diagnostics["changed_requirements_episodes"] == 1
    assert diagnostics["all_forecasts_after_deadline_episodes"] == 0
    # One shift cannot support a sensitivity claim, even with different cost levels.
    single = timing_sensitivity(tmp_path, [r for r in rows if r["timing_bias_minutes"] == 0])
    assert single["timing_tested_episodes"] == 0
    assert "not tested" in single["messages"][0]


def test_verifier_covers_multiple_grid_dimensions_fallbacks_and_whole_episodes(
    tmp_path, monkeypatch
):
    from t1fx.datasets import generate_release
    from t1fx.experiments import run_experiment
    from t1fx.generation import load_config
    from t1fx.pipeline import _code_hash
    from t1fx.research_metrics import policy_uncertainty
    from t1fx.storage import RunStore
    from t1fx.studies import StudyRequest
    from t1fx.timing import train_timing

    config = load_config(Path("configs/generation/smoke.json")).model_copy(
        update={"trade_count": 80, "trading_days": 8}
    )
    dataset = generate_release(config, tmp_path, "json")["dataset_id"]
    timing = train_timing(tmp_path, dataset)["timing_model_id"]
    from scipy.optimize import linprog

    calls = 0

    def unavailable(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls <= 2:
            return linprog(*args, **kwargs)
        raise RuntimeError("Solver unavailable for fallback coverage")

    monkeypatch.setattr("scipy.optimize.linprog", unavailable)
    request = StudyRequest(
        dataset_ids=[dataset],
        budgets=[0, 100],
        forecast_seeds=[7, 42],
        common_shock_weights=[0, 1],
        timing_bias_minutes=[-60, 60],
        scenario_count=2,
    )
    result = run_experiment(
        tmp_path,
        [dataset],
        [0, 10000],
        timing_model_id=timing,
        seeds=[7, 42],
        common_shock_weights=[0, 1],
        timing_bias_minutes=[-60, 60],
        scenario_count=2,
    )
    report = json.loads((Path(result["directory"]) / "report.json").read_text())
    rows = report["comparisons"]
    record = {
        "configuration": request.model_dump(mode="json"),
        "comparisons": rows,
        "uncertainty": report["uncertainty"],
        "reference_runs": sorted({r["run_id"] for r in rows}),
        "code_hash": _code_hash(),
    }
    store = RunStore(tmp_path / "studies")
    verified = SCRIPT["verify_results"](tmp_path, store.publish({"study.json": record}, {}))
    assert verified["episodes"] == 2 and verified["policy_rows"] == 160
    assert any("fallback policy" in m for m in verified["timing_sensitivity"]["messages"])
    assert any(u["synthetic_episodes"] == 1 for u in record["uncertainty"])
    single = deepcopy(record)
    single["configuration"]["timing_bias_minutes"] = [60]
    single["comparisons"] = [r for r in rows if r["timing_bias_minutes"] == 60]
    single["uncertainty"] = policy_uncertainty(single["comparisons"])
    single["reference_runs"] = sorted({r["run_id"] for r in single["comparisons"]})
    check = SCRIPT["verify_results"](tmp_path, store.publish({"study.json": single}, {}))
    assert check["timing_sensitivity"]["timing_tested_episodes"] == 0
    assert check["episodes_with_changed_forecast_draws"] == 0
    assert check["episodes_with_changed_scenario_lp_allocation"] == 0
    # Even internally consistent intervals/references must not hide an omitted test episode.
    record["comparisons"] = [r for r in rows if r["scenario_id"] == rows[0]["scenario_id"]]
    record["uncertainty"] = policy_uncertainty(record["comparisons"])
    record["reference_runs"] = sorted({r["run_id"] for r in record["comparisons"]})
    with pytest.raises(ValueError, match="Incomplete stress grid"):
        SCRIPT["verify_results"](tmp_path, store.publish({"study.json": record}, {}))
