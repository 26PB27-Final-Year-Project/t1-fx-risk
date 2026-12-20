"""Offline, checksum-verified workspace maintenance. Never overwrites artifacts."""

import hashlib
import json
import os
import re
import shutil
import sqlite3
import tempfile
import time
import zipfile
from contextlib import closing, contextmanager
from pathlib import Path, PurePosixPath

from t1fx.storage import canonical_bytes


@contextmanager
def _sqlite_connection(path):
    with closing(sqlite3.connect(path)) as db:
        with db:
            yield db


def inventory(root):
    root = Path(root)
    return {
        name: {
            "files": sum(1 for p in (root / name).rglob("*") if p.is_file()),
            "bytes": sum(p.stat().st_size for p in (root / name).rglob("*") if p.is_file()),
        }
        for name in (
            "datasets",
            "models",
            "timing_models",
            "runs",
            "experiments",
            "studies",
            "research",
            "research_designs",
            "ood_studies",
            "external_validations",
            "research_exports",
            "fx_cache",
        )
    }


@contextmanager
def maintenance(root):
    root = Path(root)
    if not root.is_dir():
        raise ValueError("Workspace does not exist")
    lock = root / ".maintenance.lock"
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        raise ValueError("Workspace maintenance already in progress") from None
    os.close(fd)
    try:
        db_path = root / "jobs.sqlite3"
        if db_path.exists():
            with _sqlite_connection(db_path) as db:
                # Any queued work could begin mutating files; stop/cancel it first.
                active = db.execute(
                    "SELECT COUNT(*) FROM jobs WHERE status IN ('QUEUED','RUNNING','CANCEL_REQUESTED')"
                ).fetchone()[0]
                workers = db.execute(
                    "SELECT COUNT(*) FROM workers WHERE seen_at > ?", (time.time() - 15,)
                ).fetchone()[0]
                if active or workers:
                    raise ValueError(
                        "Stop API/worker and finish or cancel queued jobs before maintenance"
                    )
        yield
    finally:
        lock.unlink(missing_ok=True)


def backup(root, destination):
    root, destination = Path(root).resolve(), Path(destination).resolve()
    if destination.is_relative_to(root) or destination.exists():
        raise ValueError("Choose a new backup file outside the workspace")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with maintenance(root), tempfile.TemporaryDirectory(dir=destination.parent) as temporary:
        temporary = Path(temporary)
        hashes = {}
        with zipfile.ZipFile(temporary / "backup.zip", "w", zipfile.ZIP_DEFLATED) as archive:
            for path in sorted(root.rglob("*")):
                if path.is_symlink():
                    raise ValueError("Workspace symlinks are not supported by backup")
                if not path.is_file() or path.name in (
                    ".maintenance.lock",
                    "jobs.sqlite3-wal",
                    "jobs.sqlite3-shm",
                ):
                    continue
                relative = path.relative_to(root).as_posix()
                if relative == "workspace-backup.json":
                    raise ValueError("Reserved backup manifest name exists in workspace")
                source = path
                if relative == "jobs.sqlite3":
                    source = temporary / "jobs.sqlite3"
                    with (
                        _sqlite_connection(path) as original,
                        _sqlite_connection(source) as snapshot,
                    ):
                        original.backup(snapshot)
                raw = source.read_bytes()
                hashes[relative] = hashlib.sha256(raw).hexdigest()
                archive.writestr(relative, raw)
                if (
                    relative != "jobs.sqlite3"
                    and hashlib.sha256(path.read_bytes()).hexdigest() != hashes[relative]
                ):
                    raise ValueError("Workspace changed during backup; stop all writers and retry")
            archive.writestr(
                "workspace-backup.json", canonical_bytes({"version": 1, "files": hashes})
            )
        # Exclusive publication prevents accidentally replacing an existing backup.
        with destination.open("xb") as target, (temporary / "backup.zip").open("rb") as source:
            shutil.copyfileobj(source, target)
    return {"backup": str(destination), "files": len(hashes), "bytes": destination.stat().st_size}


def restore(archive_path, destination):
    destination = Path(destination).resolve()
    if destination.exists():
        raise ValueError(
            "Restore requires a new workspace directory; existing files are never replaced"
        )
    destination.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive_path) as archive:
        names = archive.namelist()
        if (
            len(names) != len(set(names))
            or sum(i.file_size for i in archive.infolist()) > 10 * 1024**3
        ):
            raise ValueError("Duplicate entries or backup larger than 10 GiB")
        manifest = json.loads(archive.read("workspace-backup.json"))
        if manifest.get("version") != 1 or set(names) != set(manifest["files"]) | {
            "workspace-backup.json"
        }:
            raise ValueError("Backup manifest does not match archive entries")
        with tempfile.TemporaryDirectory(dir=destination.parent) as temporary:
            stage = Path(temporary) / "workspace"
            stage.mkdir()
            for name, checksum in manifest["files"].items():
                path = PurePosixPath(name)
                if path.is_absolute() or ".." in path.parts or "\\" in name or ":" in name:
                    raise ValueError("Unsafe backup entry")
                raw = archive.read(name)
                if hashlib.sha256(raw).hexdigest() != checksum:
                    raise ValueError("Backup checksum mismatch: " + name)
                target = stage.joinpath(*path.parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(raw)
            os.rename(stage, destination)
    return {"workspace": str(destination), "files": len(manifest["files"])}


GENERATED_DIRECTORIES = (
    "datasets",
    "models",
    "timing_models",
    "runs",
    "experiments",
    "studies",
    "research",
    "research_designs",
    "ood_studies",
    "external_validations",
    "research_exports",
    "ablations",
)
ARCHIVE_KINDS = ("dataset", "risk-model", "timing-model", "run", "experiment", "study")


def _refuse_symlinks(path):
    if path.is_symlink():
        raise ValueError("Refusing to wipe a symlinked workspace path")
    if path.is_dir() and any(child.is_symlink() for child in path.rglob("*")):
        raise ValueError("Refusing to wipe workspace symlinks")


def wipe_generated(root):
    """Delete created datasets, generated models, and the results stored with them.

    Holds the maintenance lock so a worker cannot claim new jobs during the delete.
    A job that still holds a live lease is cancelled and left in place; retry after
    it stops. Idle worker heartbeats do not block the wipe.
    """
    root = Path(root)
    if not root.is_dir():
        raise ValueError("Workspace does not exist")
    removed = []
    lock = root / ".maintenance.lock"
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        raise ValueError("Workspace maintenance already in progress") from None
    os.close(fd)
    try:
        db_path = root / "jobs.sqlite3"
        live = 0
        if db_path.exists():
            now = time.time()
            with _sqlite_connection(db_path) as db:
                db.execute(
                    """UPDATE jobs SET status='CANCELED', updated_at=?, owner=NULL, lease_until=NULL
                    WHERE status='QUEUED'""",
                    (now,),
                )
                db.execute(
                    """UPDATE jobs SET status='CANCEL_REQUESTED', updated_at=?
                    WHERE status='RUNNING' AND COALESCE(lease_until, 0)>?""",
                    (now, now),
                )
                live = db.execute(
                    """SELECT COUNT(*) FROM jobs
                    WHERE status='CANCEL_REQUESTED' AND COALESCE(lease_until, 0)>?""",
                    (now,),
                ).fetchone()[0]
        if live:
            raise ValueError(
                "A job is still writing results. Wait until it stops, then wipe again."
            )
        for name in GENERATED_DIRECTORIES:
            path = root / name
            if not path.exists() and not path.is_symlink():
                continue
            if not path.resolve().is_relative_to(root.resolve()):
                raise ValueError("Artifact directory resolves outside the workspace")
            _refuse_symlinks(path)
            shutil.rmtree(path)
            removed.append(name)
        archive = root / ".archive"
        if archive.exists() or archive.is_symlink():
            _refuse_symlinks(archive)
            for kind in ARCHIVE_KINDS:
                target = archive / kind
                if not target.exists() and not target.is_symlink():
                    continue
                _refuse_symlinks(target)
                shutil.rmtree(target)
                removed.append(".archive/" + kind)
        summary = root / "demo-summary.json"
        if summary.is_symlink():
            raise ValueError("Refusing to wipe a symlinked workspace path")
        if summary.is_file():
            summary.unlink()
            removed.append("demo-summary.json")
        if db_path.exists():
            with _sqlite_connection(db_path) as db:
                deleted = db.execute("DELETE FROM jobs").rowcount
            if deleted:
                removed.append("jobs")
        return {"removed": removed}
    finally:
        lock.unlink(missing_ok=True)


def archive_artifact(root, kind, artifact_id, *, apply=False):
    """Conservative reference scan; move unreferenced output into a local archive."""
    root = Path(root)
    roots = {
        "dataset": ("datasets", "dataset"),
        "risk-model": ("models", "model"),
        "timing-model": ("timing_models", "timing"),
        "run": ("runs", "run"),
        "experiment": ("experiments/runs", "run"),
        "study": ("studies/runs", "run"),
    }
    if kind not in roots or not re.fullmatch(roots[kind][1] + r"-[0-9a-f]{20}", artifact_id):
        raise ValueError("Invalid artifact kind or ID")
    candidate = (
        root / roots[kind][0] / (artifact_id + ".json" if kind == "timing-model" else artifact_id)
    )
    if not candidate.exists() or candidate.is_symlink():
        raise ValueError("Artifact not found or is a symlink")
    if not candidate.resolve().is_relative_to(root.resolve()):
        raise ValueError("Artifact resolves outside workspace")

    def contains(value):
        if isinstance(value, str):
            return artifact_id in value
        if isinstance(value, dict):
            return any(contains(k) or contains(v) for k, v in value.items())
        return isinstance(value, list) and any(map(contains, value))

    with maintenance(root):
        if any(path.is_symlink() for path in root.rglob("*")):
            raise ValueError("Cannot safely scan workspace symlinks")
        references = []
        for path in root.rglob("*.json"):
            if (
                path == candidate
                or candidate in path.parents
                or ".archive" in path.relative_to(root).parts
            ):
                continue
            if path.is_symlink():
                raise ValueError("Cannot safely scan workspace symlinks")
            if contains(json.loads(path.read_text())):
                references.append(path.relative_to(root).as_posix())
        if (root / "jobs.sqlite3").exists():
            with _sqlite_connection(root / "jobs.sqlite3") as db:
                for job_id, request, result in db.execute(
                    "SELECT job_id, payload, result FROM jobs"
                ):
                    if artifact_id in (request or "") or artifact_id in (result or ""):
                        references.append("job:" + job_id)
        if references:
            return {"archived": False, "references": references}
        target = root / ".archive" / kind / candidate.name
        if apply:
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists():
                raise ValueError("Archive destination already exists")
            candidate.rename(target)
        return {
            "archived": apply,
            "references": [],
            "destination": str(target),
            "dry_run": not apply,
        }
