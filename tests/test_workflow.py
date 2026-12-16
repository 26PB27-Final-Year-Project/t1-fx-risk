import json
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from t1fx.api import create_app
from t1fx.jobs import JobStore, work_once
from t1fx.workflow import WorkflowRequest, compatibility, export_record


def test_near_deadline_workflow_preset_overrides_only_when_selected():
    from datetime import date

    from t1fx.workflow import generation_config

    standard = generation_config(WorkflowRequest(kind="generate"), today=date(2026, 12, 15))
    assert all(r.value_lag == 2 and r.classification == "assumption" for r in standard.fx_routes)
    near = generation_config(
        WorkflowRequest(kind="generate", fx_timing_preset="near-deadline"),
        today=date(2026, 12, 15),
    )
    assert all(r.value_lag == 1 and r.classification == "scenario_override" for r in near.fx_routes)
    paper = generation_config(
        WorkflowRequest(
            kind="generate",
            fx_timing_preset="paper-study",
            bridge_repayment_policy="on-settlement-v1",
        ),
        today=date(2026, 12, 15),
    )
    assert paper.fx_late_minutes == 720
    assert paper.bridge_repayment_policy == "on-settlement-v1"
    assert all(r.value_lag == 1 and r.classification == "scenario_override" for r in paper.fx_routes)


def test_typed_requests_reject_paths_and_invalid_budgets():
    for fields in (
        {"path": "/tmp/a"},
        {"kind": "shell"},
        {"trade_count": True},
        {"budgets": ["NaN"]},
        {"budgets": ["1.001"]},
        {"scenario_id": "../../etc/passwd"},
    ):
        with pytest.raises(ValidationError):
            WorkflowRequest.model_validate({"kind": "generate", **fields})


def test_heartbeat_queue_and_exclusive_claims(tmp_path, monkeypatch):
    client = TestClient(create_app(tmp_path))
    jobs = JobStore(tmp_path)
    assert not client.get("/api/v1/workflow/health").json()["worker"]["available"]
    jobs.worker_ping("worker")
    assert client.get("/api/v1/workflow/health").json()["worker"]["available"]
    a = jobs.submit(None, WorkflowRequest(kind="generate"), "one")
    assert jobs.submit(None, WorkflowRequest(kind="generate"), "one")["job_id"] == a["job_id"]
    jobs.submit(None, WorkflowRequest(kind="generate", seed=3), "two")
    jobs.claim("a")
    assert jobs.claim("b") is None
    assert jobs.cancel(a["job_id"])["status"] == "CANCEL_REQUESTED"
    assert jobs.claim("b") is None
    jobs.finish(a["job_id"], "a")
    assert jobs.get(a["job_id"])["status"] == "CANCELED"
    assert jobs.claim("b")


@pytest.fixture
def prepared(tmp_path_factory):
    root = tmp_path_factory.mktemp("guided")
    jobs = JobStore(root)
    job = jobs.submit(
        None, WorkflowRequest(kind="prepare", trade_count=1000, trading_days=10), "prepare"
    )
    assert work_once(root)
    job = jobs.get(job["job_id"])
    assert job["status"] == "SUCCEEDED", job
    return root, job["result"]["outputs"]


def test_real_training_preparation_export_and_compatibility(prepared):
    root, out = prepared
    client = TestClient(create_app(root))
    catalog = client.get("/api/v1/workflow/catalog").json()
    assert len(catalog["datasets"]) == 1 and catalog["risk_models"] and catalog["timing_models"]
    datasets_only = client.get("/api/v1/workflow/catalog?include_models=false").json()
    assert datasets_only["datasets"] == catalog["datasets"]
    assert datasets_only["risk_models"] == [] and datasets_only["timing_models"] == []
    scenarios = catalog["datasets"][0]["scenarios"]
    request = WorkflowRequest(
        kind="compare",
        dataset_id=out["dataset_id"],
        scenario_id=scenarios[0]["scenario_id"],
        risk_model_id=out["risk_model_id"],
        timing_model_id=out["timing_model_id"],
    )
    assert compatibility(root, request)["eligible"]
    assert not compatibility(root, request.model_copy(update={"scenario_id": "not-a-test-day"}))[
        "eligible"
    ]
    assert not compatibility(
        root, request.model_copy(update={"kind": "prepare", "scenario_id": "not-a-test-day"})
    )["eligible"]
    record = json.loads(export_record(root, out["experiment_id"], "json"))
    assert record["configuration"]["risk_model_id"] == out["risk_model_id"]
    assert len(record["outputs"]["comparison_0"]["runs"]) == 5
    assert "budget_limit" in export_record(root, out["experiment_id"], "csv").decode()
    assert client.get(
        f"/api/v1/workflow/experiments/{out['experiment_id']}/export?format=json"
    ).headers["content-disposition"]


def test_sensitivity_keeps_rates_and_draws_fixed(prepared):
    root, out = prepared
    client = TestClient(create_app(root))
    jobs = JobStore(root)
    record = json.loads(export_record(root, out["experiment_id"], "json"))
    body = record["configuration"] | {"kind": "sensitivity", "budgets": ["0", "10000", "20000"]}
    # Record preparation configuration is normalized to its selected held-out scenario.
    response = client.post(
        "/api/v1/workflow/jobs", json=body, headers={"Idempotency-Key": "sensitivity"}
    )
    assert response.status_code == 202, response.text
    assert work_once(root)
    result = jobs.get(response.json()["job_id"])
    assert result["status"] == "SUCCEEDED", result
    from t1fx.storage import RunStore

    store = RunStore(root)
    rates = []
    draws = []
    for key, c in result["result"]["outputs"].items():
        if key.startswith("comparison_"):
            run = c["runs"][0]["run_id"]
            rates.append(store.read(run, "fx_rates.json"))
            draws.append(store.read(run, "timing_forecasts.json")["arrivals"])
    assert len(rates) == 3 and all(r == rates[0] for r in rates)
    assert all(d == draws[0] for d in draws)


def test_failed_stage_retry_preserves_dataset(tmp_path, monkeypatch):
    import t1fx.training

    real = t1fx.training.train_model
    monkeypatch.setattr(
        t1fx.training, "train_model", Mock(side_effect=RuntimeError("training failed deliberately"))
    )
    client = TestClient(create_app(tmp_path))
    jobs = JobStore(tmp_path)
    response = client.post(
        "/api/v1/workflow/jobs", json={"kind": "prepare"}, headers={"Idempotency-Key": "initial"}
    )
    assert response.status_code == 202
    work_once(tmp_path)
    job = jobs.get(response.json()["job_id"])
    assert job["status"] == "FAILED"
    dataset = job["result"]["outputs"]["dataset_id"]
    monkeypatch.setattr(t1fx.training, "train_model", real)
    retry = client.post(
        f"/api/v1/workflow/jobs/{job['job_id']}/retry",
        json={},
        headers={"Idempotency-Key": "retry"},
    )
    assert retry.status_code == 202
    work_once(tmp_path)
    next_job = jobs.get(retry.json()["job_id"])
    assert next_job["status"] == "SUCCEEDED", next_job
    assert next_job["result"]["outputs"]["dataset_id"] == dataset
    assert len(list((tmp_path / "datasets").glob("dataset-*"))) == 1


def test_worker_heartbeat_expires_and_typed_checkpoint_survives_reclaim(tmp_path, monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr("t1fx.jobs.time.time", lambda: clock[0])
    jobs = JobStore(tmp_path)
    jobs.worker_ping("a")
    assert jobs.worker_health()["available"]
    job = jobs.submit(None, WorkflowRequest(kind="generate"), "typed")
    jobs.claim("old", lease_seconds=10)
    jobs.checkpoint(
        job["job_id"], "old", "Dataset published", {"dataset_id": "dataset-" + "1" * 20}
    )
    clock[0] += 16
    assert not jobs.worker_health()["available"]
    claimed = jobs.claim("new")
    assert claimed["result"]["outputs"]["dataset_id"] == "dataset-" + "1" * 20
    assert not jobs.finish(job["job_id"], "old")


def test_generation_cannot_silently_reuse_selected_dataset(tmp_path):
    client = TestClient(create_app(tmp_path))
    response = client.post(
        "/api/v1/workflow/jobs",
        json={
            "kind": "generate",
            "dataset_id": "dataset-" + "a" * 20,
        },
        headers={"Idempotency-Key": "generate"},
    )
    assert response.status_code == 422
    assert "omit dataset_id" in response.json()["message"]
    assert response.json()["details"]["fields"]


def test_retry_publishes_checkpoint_atomically_and_scopes_idempotency(tmp_path, monkeypatch):
    jobs = JobStore(tmp_path)
    request = WorkflowRequest(kind="generate")
    first = jobs.submit(None, request, "first")
    jobs.claim("owner")
    jobs.checkpoint(first["job_id"], "owner", "Saved", {"dataset_id": "dataset-" + "a" * 20})
    jobs.finish(first["job_id"], "owner", error="Failed after saving")
    client = TestClient(create_app(tmp_path))
    original = JobStore.submit_payload
    claims = []

    def claim_immediately(self, *args, **kwargs):
        result = original(self, *args, **kwargs)
        claims.append(jobs.claim("worker"))
        return result

    monkeypatch.setattr(JobStore, "submit_payload", claim_immediately)
    url = f"/api/v1/workflow/jobs/{first['job_id']}/retry"
    response = client.post(url, json={}, headers={"Idempotency-Key": "retry"})
    assert response.status_code == 202
    assert claims[0]["result"]["outputs"]["dataset_id"] == "dataset-" + "a" * 20
    assert (
        client.post(url, json={}, headers={"Idempotency-Key": "retry"}).json()["job_id"]
        == response.json()["job_id"]
    )
    assert client.post(url, json={}, headers={"Idempotency-Key": "first"}).status_code == 409
    jobs.finish(response.json()["job_id"], "worker", error="Retry also failed")
    other_url = f"/api/v1/workflow/jobs/{response.json()['job_id']}/retry"
    assert client.post(other_url, json={}, headers={"Idempotency-Key": "retry"}).status_code == 409
    assert (
        client.post(
            "/api/v1/workflow/jobs/missing/retry", json={}, headers={"Idempotency-Key": "missing"}
        ).status_code
        == 404
    )


def test_cancel_after_generation_preserves_release_for_retry(tmp_path, monkeypatch):
    import t1fx.datasets

    real = t1fx.datasets.generate_release
    jobs = JobStore(tmp_path)
    job = jobs.submit(
        None, WorkflowRequest(kind="generate", trade_count=200, trading_days=4), "generate"
    )

    def generate_then_cancel(*args, **kwargs):
        result = real(*args, **kwargs)
        jobs.cancel(job["job_id"])
        return result

    monkeypatch.setattr(t1fx.datasets, "generate_release", generate_then_cancel)
    work_once(tmp_path)
    stopped = jobs.get(job["job_id"])
    assert stopped["status"] == "CANCELED"
    dataset_id = stopped["result"]["outputs"]["dataset_id"]
    monkeypatch.setattr(
        t1fx.datasets,
        "generate_release",
        Mock(side_effect=AssertionError("Must reuse saved release")),
    )
    client = TestClient(create_app(tmp_path))
    response = client.post(
        f"/api/v1/workflow/jobs/{job['job_id']}/retry",
        json={},
        headers={"Idempotency-Key": "retry"},
    )
    work_once(tmp_path)
    completed = jobs.get(response.json()["job_id"])
    assert completed["status"] == "SUCCEEDED", completed
    assert completed["result"]["outputs"]["dataset_id"] == dataset_id


def test_current_date_defaults_use_online_day_and_mature_window(tmp_path, monkeypatch):
    from datetime import date

    from t1fx.workflow import generation_config, recommended_start

    monkeypatch.setattr(
        "t1fx.api.online_time",
        lambda: {"utc_now": "2026-11-09T12:00:00+00:00", "source": "test://clock"},
    )
    client = TestClient(create_app(tmp_path))
    defaults = client.get("/api/v1/workflow/defaults?trading_days=10")
    assert defaults.status_code == 200
    assert defaults.json()["today"] == "2026-11-09"
    start = date.fromisoformat(defaults.json()["start_date"])
    assert start == recommended_start(date(2026, 11, 9), 10)
    assert start != recommended_start(date(2026, 11, 16), 10)
    config = generation_config(WorkflowRequest(kind="generate", start_date=start))
    assert config.market.advance(start, 34) < date(2026, 11, 9)
    assert client.get("/api/v1/workflow/defaults?trading_days=100").status_code == 422


def test_schedule_preview_matches_generated_deadlines(tmp_path):
    from t1fx.generation import generate_dataset
    from t1fx.workflow import generation_config, generation_preview

    request = WorkflowRequest(kind="generate", trade_count=80, trading_days=4)
    preview = generation_preview(request)
    generated = list(generate_dataset(generation_config(request)))
    assert len(preview["schedule"]) == len(generated) == 4
    assert sum(row["trade_count"] for row in preview["schedule"]) == 80
    for row, day in zip(preview["schedule"], generated, strict=True):
        assert row["partition"] == day.split
        assert row["decision_at"] == day.scenario.decision_at.isoformat()
        assert row["deadline_at"] == day.scenario.trades[0].contractual_deadline_at.isoformat()
        assert row["labels_mature_at"] == day.scenario.ends_at.isoformat()
    client = TestClient(create_app(tmp_path))
    response = client.post("/api/v1/workflow/preview", json=request.model_dump(mode="json"))
    assert response.status_code == 200
    assert response.json() == preview
    assert not list((tmp_path / "datasets").glob("dataset-*"))


def test_preview_rejects_invalid_dates_and_counts(tmp_path):
    client = TestClient(create_app(tmp_path))
    for fields in ({"start_date": "2026-10-11"}, {"trade_count": 0}, {"opening_cash_fraction": 2}):
        response = client.post("/api/v1/workflow/preview", json={"kind": "generate", **fields})
        assert response.status_code == 422


def test_prepare_replaces_old_model_selections(prepared):
    root, out = prepared
    request = WorkflowRequest(
        kind="prepare",
        dataset_id=out["dataset_id"],
        risk_model_id="model-" + "0" * 20,
        timing_model_id="timing-" + "0" * 20,
    )
    assert compatibility(root, request)["eligible"]
    compare = request.model_copy(update={"kind": "compare", "scenario_id": "invalid"})
    assert not compatibility(root, compare)["eligible"]


def test_generation_accepts_exact_mature_horizon_and_preview_matches_output():
    from datetime import date, timedelta

    from t1fx.generation import generate_dataset
    from t1fx.workflow import generation_config, generation_preview

    request = WorkflowRequest(
        kind="generate", start_date=date(2026, 9, 1), trade_count=83, trading_days=4
    )
    initial = generation_preview(request, today=date(2026, 12, 1))
    last = date.fromisoformat(initial["schedule"][-1]["labels_mature_at"][:10])
    preview = generation_preview(request, today=last + timedelta(days=1))
    with pytest.raises(ValueError, match="earlier start"):
        generation_config(request, today=last)
    generated = list(generate_dataset(generation_config(request, today=last + timedelta(days=1))))
    assert sum(row["trade_count"] for row in preview["schedule"]) == 83
    for row, day in zip(preview["schedule"], generated, strict=True):
        assert row["decision_at"] == day.scenario.decision_at.isoformat()
        assert row["labels_mature_at"] == day.scenario.ends_at.isoformat()
        assert row["deadline_at"] == day.scenario.trades[0].contractual_deadline_at.isoformat()
        assert row["trade_count"] == len(day.scenario.trades)


def test_preview_implicit_dates_follow_online_clock(tmp_path, monkeypatch):
    from datetime import date

    from t1fx.workflow import recommended_start

    monkeypatch.setattr(
        "t1fx.api.online_time",
        lambda: {"utc_now": "2026-09-15T12:00:00+00:00", "source": "test://clock"},
    )
    client = TestClient(create_app(tmp_path))
    response = client.post(
        "/api/v1/workflow/preview", json={"kind": "generate", "trade_count": 80, "trading_days": 4}
    )
    assert response.status_code == 200, response.text
    assert (
        response.json()["configuration"]["start_date"]
        == recommended_start(date(2026, 9, 15), 4).isoformat()
    )
    assert response.json()["schedule"][-1]["labels_mature_at"] < "2026-09-15"


def test_catalog_skips_table_decoding_and_defers_integrity_checks(prepared, monkeypatch):
    import t1fx.workflow as workflow

    root, out = prepared
    monkeypatch.setattr(
        workflow,
        "validate_dataset",
        Mock(side_effect=AssertionError("Catalog must not decode all tables")),
    )
    entry = workflow.dataset_catalog_entry(root, out["dataset_id"])
    assert entry["summary"]["trade_count"] == 1000
    path = root / "datasets" / out["dataset_id"] / "tables" / "trades.json"
    original = path.read_bytes()
    try:
        path.write_bytes(original + b" ")
        assert workflow.dataset_catalog_entry(root, out["dataset_id"]) == entry
    finally:
        path.write_bytes(original)


def test_batched_model_checks_share_validation_and_replay(prepared, monkeypatch):
    import t1fx.simulator as simulator
    import t1fx.workflow as workflow

    root, out = prepared
    scenario_id = workflow.dataset_catalog_entry(root, out["dataset_id"])["scenarios"][0][
        "scenario_id"
    ]
    body = dict(
        kind="compare",
        dataset_id=out["dataset_id"],
        scenario_id=scenario_id,
        risk_model_ids=[out["risk_model_id"], out["risk_model_id"]],
        timing_model_ids=[out["timing_model_id"]],
    )
    read = Mock(wraps=workflow.dataset_scenarios)
    replay = Mock(wraps=simulator.simulate)
    monkeypatch.setattr(workflow, "dataset_scenarios", read)
    monkeypatch.setattr(simulator, "simulate", replay)
    client = TestClient(create_app(root))
    response = client.post("/api/v1/workflow/model-choices", json=body)
    assert response.status_code == 200, response.text
    assert response.json() == {out["risk_model_id"]: [], out["timing_model_id"]: []}
    assert read.call_count == 1
    assert replay.call_count == 1
    body["scenario_id"] = "not-held-out"
    invalid = client.post("/api/v1/workflow/model-choices", json=body).json()
    assert all("held-out" in reasons[0] for reasons in invalid.values())
    body["risk_model_ids"] = ["../../outside"]
    assert client.post("/api/v1/workflow/model-choices", json=body).status_code == 422


def test_existing_dataset_operations_do_not_resolve_generation_dates(prepared, monkeypatch):
    import t1fx.workflow as workflow

    root, out = prepared
    monkeypatch.setattr(
        workflow,
        "recommended_start",
        Mock(side_effect=AssertionError("No generation dates for existing datasets")),
    )
    monkeypatch.setattr(
        workflow,
        "online_time",
        Mock(side_effect=AssertionError("No generation clock for existing datasets")),
    )
    request = WorkflowRequest(kind="train-timing", dataset_id=out["dataset_id"])
    assert request.start_date is None
    result = workflow.execute_job(
        root, request.model_dump(mode="json"), {"outputs": out}, lambda *_: None
    )
    assert result["outputs"]["timing_model_id"] == out["timing_model_id"]
    # A failed generation job with a completed dataset also resumes without a new calendar.
    result = workflow.execute_job(
        root,
        WorkflowRequest(kind="generate").model_dump(mode="json"),
        {"outputs": {"dataset_id": out["dataset_id"]}},
        lambda *_: None,
    )
    assert result["outputs"]["dataset_id"] == out["dataset_id"]


def test_generation_submission_and_worker_use_online_clock_with_wrong_host_clock(
    tmp_path, monkeypatch
):
    from datetime import UTC, datetime

    import t1fx.workflow as workflow

    def clock():
        return {"utc_now": "2026-09-15T12:00:00+00:00", "source": "test://clock"}

    class WrongHostClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2000, 1, 1, tzinfo=UTC)

    monkeypatch.setattr(workflow, "datetime", WrongHostClock)
    monkeypatch.setattr(workflow, "online_time", clock)
    monkeypatch.setattr("t1fx.api.online_time", clock)
    client = TestClient(create_app(tmp_path))
    response = client.post(
        "/api/v1/workflow/jobs",
        json={"kind": "generate", "trade_count": 80, "trading_days": 4},
        headers={"Idempotency-Key": "wrong-host-clock"},
    )
    assert response.status_code == 202, response.text
    submitted = response.json()
    assert submitted["request"]["start_date"].startswith("2026-")
    assert work_once(tmp_path)
    job = JobStore(tmp_path).get(submitted["job_id"])
    assert job["status"] == "SUCCEEDED", job
    config = json.loads(
        (
            tmp_path / "datasets" / job["result"]["outputs"]["dataset_id"] / "resolved_config.json"
        ).read_text()
    )
    assert config["start_date"] == submitted["request"]["start_date"]


def test_comparison_checks_tables_once_but_rechecks_bytes(prepared, monkeypatch):
    import t1fx.datasets as datasets
    import t1fx.workflow as workflow

    root, out = prepared
    record = json.loads(export_record(root, out["experiment_id"], "json"))
    datasets._VALIDATED.clear()
    semantic = Mock(wraps=datasets._validate_table_relations)
    hashes = Mock(wraps=datasets._hash_file)
    monkeypatch.setattr(datasets, "_validate_table_relations", semantic)
    monkeypatch.setattr(datasets, "_hash_file", hashes)
    payload = record["configuration"] | {"kind": "compare"}
    workflow.execute_job(root, payload, {"outputs": out}, lambda *_: None)
    assert semantic.call_count == 1
    assert hashes.call_count > len(record["dataset_manifest"]["files"])


@pytest.mark.parametrize("contents", ["{}", "{broken", "[]", None])
def test_catalog_isolates_damaged_experiments(prepared, contents):
    root, out = prepared
    bad_id = "run-" + "f" * 20
    directory = root / "experiments" / "runs" / bad_id
    directory.mkdir()
    path = directory / "manifest.json"
    try:
        if contents is not None:
            path.write_text(contents)
        client = TestClient(create_app(root))
        for suffix in ("", "?include_models=false"):
            response = client.get("/api/v1/workflow/catalog" + suffix)
            assert response.status_code == 200, response.text
            catalog = response.json()
            assert out["dataset_id"] in {item["dataset_id"] for item in catalog["datasets"]}
            assert out["experiment_id"] in {
                item["experiment_id"] for item in catalog["experiments"]
            }
            assert bad_id not in {item["experiment_id"] for item in catalog["experiments"]}
            assert any(error["artifact"] == bad_id for error in catalog["errors"])
            if not suffix:
                assert out["risk_model_id"] in {m["model_id"] for m in catalog["risk_models"]}
    finally:
        path.unlink(missing_ok=True)
        directory.rmdir()


def test_saved_dataset_ignores_invalid_unused_generation_fields():
    request = WorkflowRequest(
        kind="train-risk",
        dataset_id="dataset-" + "a" * 20,
        start_date="invalid",
        trade_count="",
        trading_days="",
        seed="",
    )
    assert request.trade_count == 1000
    assert WorkflowRequest(kind="generate", trade_count=50000).trade_count == 50000
    with pytest.raises(ValidationError):
        WorkflowRequest(kind="generate", trade_count=50001)
    with pytest.raises(ValidationError):
        WorkflowRequest(kind="generate", trade_count="")


def test_damaged_run_does_not_hide_healthy_runs(prepared):
    root, out = prepared
    directory = root / "runs" / ("run-" + "f" * 20)
    directory.mkdir()
    path = directory / "manifest.json"
    path.write_text("{}")
    try:
        client = TestClient(create_app(root))
        response = client.get("/api/v1/runs")
        assert response.status_code == 200
        assert out["reference_run"] in {r["run_id"] for r in response.json()["items"]}
        assert any(e["artifact"] == directory.name for e in response.json()["errors"])
        assert client.get("/health/ready").status_code == 200
    finally:
        path.unlink()
        directory.rmdir()


def test_study_job_recovery_real_training_and_exports(prepared, monkeypatch):
    from t1fx import experiments

    root, out = prepared
    client = TestClient(create_app(root))
    jobs = JobStore(root)
    payload = {
        "kind": "study",
        "dataset_ids": [out["dataset_id"]],
        "budgets": ["0", "100"],
        "forecast_seeds": [42],
        "common_shock_weights": [0.5],
        "scenario_count": 5,
        "feature_ablations": True,
    }
    assert (
        client.post(
            "/api/v1/studies/jobs",
            json=payload | {"dataset_ids": ["../../etc"]},
            headers={"Idempotency-Key": "bad-study"},
        ).status_code
        == 422
    )
    original = experiments.run_comparison
    calls = []

    def fail_second(*args, **kwargs):
        calls.append(1)
        if len(calls) == 2:
            raise RuntimeError("Interrupted study")
        return original(*args, **kwargs)

    monkeypatch.setattr(experiments, "run_comparison", fail_second)
    response = client.post(
        "/api/v1/studies/jobs", json=payload, headers={"Idempotency-Key": "study"}
    )
    assert response.status_code == 202, response.text
    assert (
        client.post(
            "/api/v1/studies/jobs", json=payload, headers={"Idempotency-Key": "study"}
        ).json()["job_id"]
        == response.json()["job_id"]
    )
    work_once(root)
    failed = jobs.get(response.json()["job_id"])
    assert failed["status"] == "FAILED"
    assert failed["result"]["outputs"]["study_progress"]["completed"] == 1
    monkeypatch.setattr(experiments, "run_comparison", original)
    retry = client.post(
        f"/api/v1/workflow/jobs/{failed['job_id']}/retry",
        json={},
        headers={"Idempotency-Key": "study-retry"},
    )
    assert retry.status_code == 202
    work_once(root)
    done = jobs.get(retry.json()["job_id"])
    assert done["status"] == "SUCCEEDED", done
    study_id = done["result"]["outputs"]["study_id"]
    report = client.get("/api/v1/studies/" + study_id).json()
    assert report["model_evaluation"][out["dataset_id"]]["risk_metrics"]
    assert len(report["model_evaluation"][out["dataset_id"]]["ablations"]["groups"]) == 4
    assert report["uncertainty"][0]["synthetic_episodes"] == 2
    assert client.get(f"/api/v1/studies/{study_id}/export?format=json").json() == report
    assert (
        "cost_saved_vs_no_reserve"
        in client.get(f"/api/v1/studies/{study_id}/export?format=csv").text
    )
    assert {"study_id": study_id} in client.get("/api/v1/studies").json()["studies"]


def test_study_submission_returns_422_on_validation_error(prepared):
    root, out = prepared
    client = TestClient(create_app(root))
    missing = client.post(
        "/api/v1/studies/jobs",
        json={"kind": "study", "dataset_ids": ["dataset-" + "0" * 20]},
        headers={"Idempotency-Key": "missing-study-dataset"},
    )
    assert missing.status_code == 422
    too_many = client.post(
        "/api/v1/studies/jobs",
        json={
            "kind": "study",
            "dataset_ids": [out["dataset_id"]],
            "budgets": [0, 1000, 2000, 3000, 4000, 5000],
            "forecast_seeds": [1, 2, 3, 4, 5],
            "common_shock_weights": [0.1, 0.5, 0.9],
            "timing_bias_minutes": [-60, 0, 60],
        },
        headers={"Idempotency-Key": "oversized-study"},
    )
    assert too_many.status_code == 422
    assert "limit is 240" in too_many.json()["message"]


def test_ui_endpoints_expose_fitted_dependence_rolling_treasury_and_external_validation(prepared):
    root, out = prepared
    client = TestClient(create_app(root))
    jobs = JobStore(root)

    # 1. Train fitted-timing-dependence-v1 via workflow API and compare using fitted weight (common_shock_weight=None).
    train_res = client.post(
        "/api/v1/workflow/jobs",
        json={
            "kind": "train-timing",
            "dataset_id": out["dataset_id"],
            "timing_method": "fitted-timing-dependence-v1",
        },
        headers={"Idempotency-Key": "ui-train-fitted"},
    )
    assert train_res.status_code == 202, train_res.text
    assert work_once(root)
    fitted_job = jobs.get(train_res.json()["job_id"])
    assert fitted_job["status"] == "SUCCEEDED", fitted_job
    fitted_timing_id = fitted_job["result"]["outputs"]["timing_model_id"]
    catalog = client.get("/api/v1/workflow/catalog").json()
    fitted_entry = next(
        m for m in catalog["timing_models"] if m["model_id"] == fitted_timing_id
    )
    assert fitted_entry["method"] == "fitted-timing-dependence-v1"
    assert fitted_entry["fitted_common_shock_weight"] is not None

    scenario_id = catalog["datasets"][0]["scenarios"][0]["scenario_id"]
    cmp_res = client.post(
        "/api/v1/workflow/jobs",
        json={
            "kind": "compare",
            "dataset_id": out["dataset_id"],
            "scenario_id": scenario_id,
            "timing_model_id": fitted_timing_id,
            "common_shock_weight": None,
        },
        headers={"Idempotency-Key": "ui-compare-fitted"},
    )
    assert cmp_res.status_code == 202, cmp_res.text
    assert work_once(root)
    cmp_job = jobs.get(cmp_res.json()["job_id"])
    assert cmp_job["status"] == "SUCCEEDED", cmp_job
    run_id = cmp_job["result"]["outputs"]["comparison_0"]["runs"][-1]["run_id"]
    assert client.get(f"/api/v1/runs/{run_id}").json()["common_shock_weight"] == fitted_entry[
        "fitted_common_shock_weight"
    ]

    # 2. Rolling multi-day treasury replay endpoint.
    rolling = client.post(
        "/api/v1/workflow/rolling-treasury",
        json={
            "dataset_id": out["dataset_id"],
            "bridge_capacity_usd": "30000",
            "window1_draw_usd": "1000",
        },
    )
    assert rolling.status_code == 200, rolling.text
    windows = rolling.json()["windows"]
    assert len(windows) >= 1 and all(w["conserved"] for w in windows)

    # 3. External validation example + evaluate + list endpoints.
    example = client.get(
        "/api/v1/external-validations/example", params={"dataset_id": out["dataset_id"]}
    )
    assert example.status_code == 200, example.text
    scored = client.post(
        "/api/v1/external-validations",
        json={"model_id": out["risk_model_id"], "evaluation": example.json()},
    )
    assert scored.status_code == 200, scored.text
    assert scored.json()["report"]["accuracy_scope"] == "synthetic_example"
    listed = client.get("/api/v1/external-validations").json()
    assert any(item["validation_id"] == scored.json()["validation_id"] for item in listed["items"])
