import hashlib
import json
import time
import zipfile

import pytest
from fastapi.testclient import TestClient

from t1fx.api import create_app
from t1fx.jobs import JobConflict, JobStore
from t1fx.storage import RunStore
from t1fx.workspace import archive_artifact, backup, inventory, maintenance, restore, wipe_generated


def test_backup_restore_and_reference_aware_archive(tmp_path):
    root = tmp_path / "workspace"
    jobs = JobStore(root)
    store = RunStore(root)
    run = store.publish({"test.json": {"value": 12}}, {})
    reference = store.publish({"reference.json": {"run_id": run}}, {})
    blocked = archive_artifact(root, "run", run, apply=True)
    assert blocked["references"] and not blocked["archived"]
    assert not archive_artifact(root, "run", reference)["archived"]
    assert archive_artifact(root, "run", reference, apply=True)["archived"]
    research = RunStore(root / "ood_studies").publish({"study.json": {"reference_runs": [run]}}, {})
    assert inventory(root)["ood_studies"]["files"] == 2
    assert any("ood_studies/" in ref for ref in archive_artifact(root, "run", run)["references"])
    target = tmp_path / "backup.zip"
    backup(root, target)
    destination = tmp_path / "restored"
    restore(target, destination)
    assert RunStore(destination).read(run, "test.json") == {"value": 12}
    assert RunStore(destination / "ood_studies").read(research, "study.json") == {
        "reference_runs": [run]
    }
    with jobs.connection() as db:
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    with pytest.raises(ValueError, match="new workspace"):
        restore(target, destination)
    with pytest.raises(ValueError, match="new backup"):
        backup(root, target)


def test_wipe_generated_removes_datasets_models_and_their_results(tmp_path):
    root = tmp_path / "workspace"
    jobs = JobStore(root)
    jobs.worker_ping("idle")
    store = RunStore(root)
    run = store.publish({"scenario.json": {"value": 1}}, {})
    (root / "datasets" / "dataset-abc").mkdir(parents=True)
    (root / "datasets" / "dataset-abc" / "manifest.json").write_text("{}")
    (root / "models" / "model-abc").mkdir(parents=True)
    (root / "timing_models").mkdir()
    (root / "timing_models" / "timing-abc.json").write_text("{}")
    (root / "experiments").mkdir()
    (root / "experiments" / "note.txt").write_text("kept-out", encoding="utf-8")
    (root / ".archive" / "dataset" / "dataset-abc").mkdir(parents=True)
    (root / "fx_cache").mkdir()
    (root / "fx_cache" / "rates.json").write_text("{}", encoding="utf-8")
    (root / "demo-summary.json").write_text("{}", encoding="utf-8")
    (root / "keep.txt").write_text("stay", encoding="utf-8")
    with jobs.connection() as db:
        db.execute(
            """INSERT INTO jobs (job_id, idempotency_key, request_hash, payload, status,
            created_at, updated_at, attempts) VALUES (?,?,?,?,?,?,?,?)""",
            ("job-done", "done", "hash", "{}", "SUCCEEDED", 1, 1, 1),
        )
    removed = wipe_generated(root)
    assert "datasets" in removed["removed"]
    assert "models" in removed["removed"]
    assert "runs" in removed["removed"]
    assert "jobs" in removed["removed"]
    assert not (root / "datasets").exists()
    assert not (root / "models").exists()
    assert not (root / "timing_models").exists()
    assert not (root / "runs" / run).exists()
    assert not (root / "experiments").exists()
    assert not (root / ".archive" / "dataset").exists()
    assert not (root / "demo-summary.json").exists()
    assert (root / "fx_cache" / "rates.json").read_text() == "{}"
    assert (root / "keep.txt").read_text() == "stay"
    with jobs.connection() as db:
        assert db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 0
        assert db.execute("SELECT COUNT(*) FROM workers").fetchone()[0] == 1


def test_wipe_generated_leaves_files_while_a_job_is_writing(tmp_path):
    root = tmp_path / "workspace"
    jobs = JobStore(root)
    target = root / "datasets" / "dataset-abc"
    target.mkdir(parents=True)
    now = time.time()
    with jobs.connection() as db:
        db.execute(
            """INSERT INTO jobs (job_id, idempotency_key, request_hash, payload, status,
            created_at, updated_at, owner, lease_until, attempts) VALUES (?,?,?,?,?,?,?,?,?,?)""",
            ("job-live", "live", "hash", "{}", "RUNNING", now, now, "worker", now + 10_000, 1),
        )
    with pytest.raises(ValueError, match="still writing"):
        wipe_generated(root)
    assert target.is_dir()
    with jobs.connection() as db:
        status = db.execute("SELECT status FROM jobs WHERE job_id='job-live'").fetchone()[0]
    assert status == "CANCEL_REQUESTED"


def test_wipe_endpoint_requires_confirmation(tmp_path):
    (tmp_path / "datasets").mkdir()
    client = TestClient(create_app(tmp_path))
    rejected = client.post("/api/v1/workspace/wipe", json={})
    assert rejected.status_code == 422
    assert (tmp_path / "datasets").is_dir()
    wiped = client.post("/api/v1/workspace/wipe", json={"confirm": "wipe"})
    assert wiped.status_code == 200
    assert wiped.json()["removed"] == ["datasets"]
    assert not (tmp_path / "datasets").exists()


def test_maintenance_blocks_live_workers_jobs_and_symlinks(tmp_path):
    root = tmp_path / "workspace"
    jobs = JobStore(root)
    jobs.worker_ping("live")
    with pytest.raises(ValueError, match="Stop API"):
        backup(root, tmp_path / "backup.zip")
    with jobs.connection() as db:
        db.execute("DELETE FROM workers")
    with maintenance(root):
        assert jobs.claim("worker") is None
        with pytest.raises(JobConflict, match="maintenance"):
            jobs.submit_payload({"kind": "generate"}, "job")
    try:
        (root / "link").symlink_to(tmp_path)
    except OSError:
        pytest.skip("Platform does not permit symlinks")
    with pytest.raises(ValueError, match="symlink"):
        backup(root, tmp_path / "backup.zip")


@pytest.mark.parametrize("name, checksum", [("../escape", None), ("data.json", "bad")])
def test_restore_rejects_path_traversal_and_corrupt_files(tmp_path, name, checksum):
    path = tmp_path / "bad.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(name, "{}")
        archive.writestr(
            "workspace-backup.json",
            json.dumps(
                {"version": 1, "files": {name: checksum or hashlib.sha256(b"{}").hexdigest()}}
            ),
        )
    with pytest.raises(ValueError):
        restore(path, tmp_path / "restore")
    assert not (tmp_path / "restore").exists()
    assert not (tmp_path / "escape").exists()


def test_workspace_maintenance_and_backup_close_sqlite_connections(tmp_path, monkeypatch):
    import sqlite3

    root = tmp_path / "workspace"
    JobStore(root)
    run = RunStore(root).publish({"test.json": {"value": 12}}, {})
    opened = []
    real_connect = sqlite3.connect

    class TrackedConnection:
        def __init__(self, conn):
            self._conn = conn
            self.closed = False

        def close(self):
            self.closed = True
            return self._conn.close()

        def __enter__(self):
            self._conn.__enter__()
            return self

        def __exit__(self, *args):
            return self._conn.__exit__(*args)

        def backup(self, target, *args, **kwargs):
            return self._conn.backup(
                target._conn if isinstance(target, TrackedConnection) else target, *args, **kwargs
            )

        def __getattr__(self, name):
            return getattr(self._conn, name)

    def tracked_connect(*args, **kwargs):
        wrapped = TrackedConnection(real_connect(*args, **kwargs))
        opened.append(wrapped)
        return wrapped

    monkeypatch.setattr("t1fx.workspace.sqlite3.connect", tracked_connect)
    backup(root, tmp_path / "backup.zip")
    archive_artifact(root, "run", run)
    assert len(opened) == 5
    assert all(conn.closed for conn in opened)
