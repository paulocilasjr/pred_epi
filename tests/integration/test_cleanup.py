"""Actual PostgreSQL transactions and Linux filesystem cleanup regression tests."""
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
import shutil

import pytest
from sqlalchemy import event, select
from sqlalchemy.orm import Session

from app.api.routes import create_app
from app.db.models import Attempt, GarbageCollection, Job, Owner, Task, Upload, new_id, utcnow
from app.jobs import cleanup
from app.jobs.artifacts import upload_path
from fastapi.testclient import TestClient
from test_backend import environment, upload, job, attempts

HEADERS = {"Authorization": "Bearer " + "a" * 40}


def cancelled(client, uploaded=None):
    uploaded = uploaded or upload(client)
    created = job(client, uploaded)
    response = client.post(f"/api/v1/jobs/{created['job_id']}/cancel", headers=HEADERS)
    assert response.status_code == 200
    return uploaded, created


def locked_delete(session, job_id):
    session.scalar(select(Owner).where(Owner.id == "alice").with_for_update())
    stored = session.scalar(select(Job).where(Job.id == job_id).with_for_update())
    cleanup.queue_job_deletion(session, stored)


def test_transaction_rollback_keeps_database_and_files(environment):
    settings, sessions, client = environment
    uploaded, created = cancelled(client)
    original = upload_path(settings.data_dir, uploaded["upload_id"])
    directory = settings.data_dir / "jobs" / created["job_id"]
    directory.mkdir(parents=True)
    (directory / "result").write_bytes(b"keep")
    with pytest.raises(RuntimeError):
        with sessions.begin() as session:
            locked_delete(session, created["job_id"])
            session.flush()
            assert cleanup.collect_pending(settings, sessions) == 0
            raise RuntimeError("commit never happens")
    with sessions() as session:
        assert session.get(Job, created["job_id"]) is not None
        assert session.get(Upload, uploaded["upload_id"]) is not None
        assert session.scalar(select(GarbageCollection)) is None
    assert original.read_bytes() == b">x\nACDE\n"
    assert (directory / "result").read_bytes() == b"keep"


def test_endpoint_commit_failure_never_removes_files(environment):
    settings, sessions, client = environment
    uploaded, created = cancelled(client)
    def reject_commit(session):
        if any(isinstance(item, GarbageCollection) for item in session.new) or session.scalar(select(GarbageCollection)):
            raise RuntimeError("simulated commit failure")
    event.listen(Session, "before_commit", reject_commit)
    try:
        with pytest.raises(RuntimeError, match="simulated commit"):
            client.delete(f"/api/v1/jobs/{created['job_id']}", headers=HEADERS)
    finally:
        event.remove(Session, "before_commit", reject_commit)
    assert upload_path(settings.data_dir, uploaded["upload_id"]).exists()
    with sessions() as session:
        assert session.get(Job, created["job_id"]) is not None
        assert session.scalar(select(GarbageCollection)) is None


def test_failed_gc_retries_and_preserves_storage_quota(environment, monkeypatch):
    settings, sessions, client = environment
    uploaded, created = cancelled(client)
    original = upload_path(settings.data_dir, uploaded["upload_id"])
    real_remove = cleanup.remove_object
    def fail_remove(*args):
        raise PermissionError("busy")
    monkeypatch.setattr(cleanup, "remove_object", fail_remove)
    assert client.delete(f"/api/v1/jobs/{created['job_id']}", headers=HEADERS).status_code == 204
    with sessions() as session:
        assert session.get(Job, created["job_id"]) is None
        assert cleanup.pending_upload_bytes(session, "alice") == len(b">x\nACDE\n")
        assert all(item.attempts == 1 for item in session.scalars(select(GarbageCollection)))
    assert original.exists()
    quota_client = TestClient(create_app(replace(settings, max_stored_bytes=len(b">x\nACDE\n"))))
    response = quota_client.post("/api/v1/uploads", headers=HEADERS, files={"file": ("x.fa", b">x\nACDE\n")})
    assert response.status_code == 429
    monkeypatch.setattr(cleanup, "remove_object", real_remove)
    assert cleanup.collect_pending(settings, sessions) == 2
    assert not original.exists()
    assert cleanup.collect_pending(settings, sessions) == 0
    with sessions() as session:
        assert cleanup.pending_upload_bytes(session, "alice") == 0


def test_restart_after_remove_before_gc_commit_is_safe(environment):
    settings, sessions, client = environment
    uploaded, created = cancelled(client)
    with sessions.begin() as session:
        locked_delete(session, created["job_id"])
    # Simulate collector dying after filesystem removal, before intent deletion.
    cleanup.remove_object(settings.data_dir, "uploads", uploaded["upload_id"])
    assert cleanup.collect_pending(settings, sessions) == 2
    with sessions() as session:
        assert session.scalar(select(GarbageCollection)) is None


def test_shared_upload_kept_until_last_job_deleted(environment):
    settings, sessions, client = environment
    uploaded, first = cancelled(client)
    second = job(client, uploaded)
    assert client.delete(f"/api/v1/jobs/{first['job_id']}", headers=HEADERS).status_code == 204
    assert upload_path(settings.data_dir, uploaded["upload_id"]).exists()
    with sessions() as session:
        assert session.get(Upload, uploaded["upload_id"]) is not None
        assert session.get(Job, second["job_id"]) is not None


def test_retention_excludes_running_uncertain_recent_and_shared_uploads(environment):
    settings, sessions, client = environment
    old_upload, old = cancelled(client)
    recent_upload, recent = cancelled(client)
    running_upload = upload(client)
    running = job(client, running_upload)
    uncertain_upload, uncertain = cancelled(client)
    unused_old = upload(client)
    unused_new = upload(client)
    cutoff = utcnow() - timedelta(days=31)
    with sessions.begin() as session:
        for job_id in (old["job_id"], running["job_id"], uncertain["job_id"]):
            session.get(Job, job_id).updated_at = cutoff
        session.get(Job, running["job_id"]).status = "running"
        attempt = session.scalar(select(Attempt).join(Task).where(Task.job_id == uncertain["job_id"]))
        attempt.started_at = cutoff
        attempt.finished_at = cutoff
        for uploaded in (unused_old, running_upload, uncertain_upload):
            session.get(Upload, uploaded["upload_id"]).created_at = cutoff
    with sessions.begin() as session:
        assert cleanup.enqueue_retention(session, 0) == 0
    with sessions.begin() as session:
        assert cleanup.enqueue_retention(session) == 2
    assert cleanup.collect_pending(settings, sessions) == 3
    with sessions() as session:
        assert session.get(Job, old["job_id"]) is None
        for created in (recent, running, uncertain):
            assert session.get(Job, created["job_id"]) is not None
        for uploaded in (recent_upload, running_upload, uncertain_upload, unused_new):
            assert session.get(Upload, uploaded["upload_id"]) is not None
            assert upload_path(settings.data_dir, uploaded["upload_id"]).exists()
        assert session.get(Upload, unused_old["upload_id"]) is None
    assert client.delete(f"/api/v1/jobs/{uncertain['job_id']}", headers=HEADERS).status_code == 409


def test_active_attempt_cannot_hide_under_terminal_job(environment):
    settings, sessions, client = environment
    uploaded, created = cancelled(client)
    with sessions.begin() as session:
        session.get(Attempt, attempts(sessions)[0].id).status = "running"
    assert client.delete(f"/api/v1/jobs/{created['job_id']}", headers=HEADERS).status_code == 409
    assert upload_path(settings.data_dir, uploaded["upload_id"]).exists()


@pytest.mark.skipif(not shutil.rmtree.avoids_symlink_attacks, reason="POSIX race-resistant deletion required")
def test_gc_containment_and_internal_symlinks(environment, tmp_path):
    settings, sessions, client = environment
    uploaded = upload(client)
    outside = tmp_path / "outside"
    outside.mkdir()
    sentinel = outside / "sentinel"
    sentinel.write_bytes(b"keep")
    jobs = settings.data_dir / "jobs"
    jobs.mkdir()
    object_id = new_id()
    (jobs / object_id).symlink_to(outside, target_is_directory=True)
    with sessions.begin() as session:
        session.add(GarbageCollection(owner_id="alice", kind="jobs", object_id=object_id))
    assert cleanup.collect_pending(settings, sessions) == 0
    assert sentinel.read_bytes() == b"keep"
    (jobs / object_id).unlink()
    (jobs / object_id).mkdir()
    (jobs / object_id / "link").symlink_to(outside, target_is_directory=True)
    assert cleanup.collect_pending(settings, sessions) == 1
    assert sentinel.read_bytes() == b"keep"
    with pytest.raises(ValueError):
        cleanup.remove_object(settings.data_dir, "jobs", "../../outside")
    with pytest.raises(ValueError):
        cleanup.remove_object(settings.data_dir, "../outside", new_id())
    jobs.rmdir()
    jobs.symlink_to(outside, target_is_directory=True)
    with pytest.raises(OSError):
        cleanup.remove_object(settings.data_dir, "jobs", new_id())
    assert sentinel.read_bytes() == b"keep"
    assert upload_path(settings.data_dir, uploaded["upload_id"]).exists()


def test_retention_skips_owner_with_inflight_submission(environment):
    settings, sessions, client = environment
    uploaded = upload(client)
    with sessions.begin() as session:
        session.get(Upload, uploaded["upload_id"]).created_at = utcnow() - timedelta(days=31)
    with sessions.begin() as submitting:
        submitting.scalar(select(Owner).where(Owner.id == "alice").with_for_update())
        with sessions.begin() as collector:
            assert cleanup.enqueue_retention(collector) == 0
    assert upload_path(settings.data_dir, uploaded["upload_id"]).exists()
    with sessions.begin() as session:
        assert cleanup.enqueue_retention(session) == 1


def test_uncertain_old_job_does_not_starve_limited_retention_batch(environment):
    settings, sessions, client = environment
    _, uncertain = cancelled(client)
    _, eligible = cancelled(client)
    with sessions.begin() as session:
        session.get(Job, uncertain["job_id"]).updated_at = utcnow() - timedelta(days=40)
        session.get(Job, eligible["job_id"]).updated_at = utcnow() - timedelta(days=31)
        attempt = session.scalar(select(Attempt).join(Task).where(Task.job_id == uncertain["job_id"]))
        attempt.started_at = utcnow() - timedelta(days=40)
    with sessions.begin() as session:
        assert cleanup.enqueue_retention(session, limit=1) == 1
    with sessions() as session:
        assert session.get(Job, eligible["job_id"]) is None
        assert session.get(Job, uncertain["job_id"]) is not None


def test_retention_environment_optout(environment, monkeypatch):
    settings, sessions, client = environment
    _, created = cancelled(client)
    with sessions.begin() as session:
        session.get(Job, created["job_id"]).updated_at = utcnow() - timedelta(days=31)
    monkeypatch.setenv("PRED_EPI_RETENTION_DAYS", "0")
    if hasattr(settings, "retention_days"):
        settings = replace(settings, retention_days=0)
    assert cleanup.run_cleanup(settings, sessions) == {"expired": 0, "removed": 0}
    with sessions() as session:
        assert session.get(Job, created["job_id"]) is not None


def test_reference_guard_prevents_accidental_live_object_removal(environment):
    settings, sessions, client = environment
    uploaded = upload(client)
    with sessions.begin() as session:
        session.add(GarbageCollection(owner_id="alice", kind="uploads", object_id=uploaded["upload_id"], size_bytes=0))
    assert cleanup.collect_pending(settings, sessions) == 0
    assert upload_path(settings.data_dir, uploaded["upload_id"]).exists()
