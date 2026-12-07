"""Commit deletion intent first; collect only unreferenced, stopped work.

Run with ``python -m app.jobs.cleanup`` for a single retention/GC cycle.
No filesystem orphan scan is performed: uncommitted uploads and uncertain
worker processes must not be mistaken for garbage.
"""
from datetime import timedelta
import os
import shutil
import stat

from sqlalchemy import func, select

from ..db.models import Attempt, GarbageCollection, Job, Owner, Task, Upload, utcnow
from .artifacts import identifier
from .service import JOB_TERMINAL, TERMINAL


def pending_upload_bytes(session, owner_id):
    return session.scalar(select(func.coalesce(func.sum(GarbageCollection.size_bytes), 0)).where(
        GarbageCollection.owner_id == owner_id, GarbageCollection.kind == "uploads"))


def _queue_upload(session, upload):
    session.add(GarbageCollection(owner_id=upload.owner_id, kind="uploads", object_id=upload.id,
                                  size_bytes=upload.size_bytes))
    session.delete(upload)


def queue_job_deletion(session, job):
    """Caller holds owner then job locks. This function never touches files."""
    if job.status not in JOB_TERMINAL:
        raise ValueError("Cancel the job and wait for active attempts to stop before deletion")
    tasks = list(session.scalars(select(Task).where(Task.job_id == job.id)))
    attempts = list(session.scalars(select(Attempt).join(Task).where(Task.job_id == job.id)))
    if any(task.status not in TERMINAL for task in tasks) or any(
        attempt.status not in TERMINAL or
        (attempt.started_at is not None and getattr(attempt, "process_stopped_at", None) is None)
        for attempt in attempts
    ):
        raise ValueError("Active or unconfirmed stopped attempts prevent deletion")
    uploaded_id = job.upload_id
    session.add(GarbageCollection(owner_id=job.owner_id, kind="jobs", object_id=job.id))
    session.delete(job)  # PostgreSQL cascades tasks, attempts and dispatch events.
    session.flush()
    remaining = session.scalar(select(Job.id).where(Job.upload_id == uploaded_id).limit(1))
    if remaining is None:
        upload = session.scalar(select(Upload).where(Upload.id == uploaded_id).with_for_update())
        if upload is not None:
            _queue_upload(session, upload)


def enqueue_retention(session, retention_days=30, *, now=None, limit=100):
    """Expire terminal jobs by last transition, and genuinely old unused uploads.

    Zero disables automatic retention (explicit deletion remains available).
    Owner locks serialize this with upload/job submission and quota checks.
    """
    if retention_days < 0:
        raise ValueError("Retention days must be nonnegative")
    if retention_days == 0:
        return 0
    cutoff = (now or utcnow()) - timedelta(days=retention_days)
    stopped_at = getattr(Attempt, "process_stopped_at", None)
    unsafe_attempt = (Attempt.status.not_in(TERMINAL)) | (
        Attempt.started_at.is_not(None) & (stopped_at.is_(None) if stopped_at is not None else True))
    unsafe_job = select(Attempt.id).join(Task).where(Task.job_id == Job.id, unsafe_attempt).exists()
    candidates = list(session.execute(select(Job.id, Job.owner_id).where(
        Job.status.in_(JOB_TERMINAL), Job.updated_at < cutoff, ~unsafe_job
    ).order_by(Job.updated_at, Job.id).limit(limit)))
    count = 0
    for job_id, owner_id in candidates:
        if session.scalar(select(Owner).where(Owner.id == owner_id).with_for_update(skip_locked=True)) is None:
            continue
        job = session.scalar(select(Job).where(Job.id == job_id).with_for_update().execution_options(populate_existing=True))
        if job is None or job.status not in JOB_TERMINAL or job.updated_at >= cutoff:
            continue
        try:
            queue_job_deletion(session, job)
        except ValueError:
            continue
        count += 1
    uploads = list(session.execute(select(Upload.id, Upload.owner_id).where(
        Upload.created_at < cutoff, ~select(Job.id).where(Job.upload_id == Upload.id).exists()
    ).order_by(Upload.created_at).limit(limit)))
    for upload_id, owner_id in uploads:
        if session.scalar(select(Owner).where(Owner.id == owner_id).with_for_update(skip_locked=True)) is None:
            continue
        upload = session.scalar(select(Upload).where(Upload.id == upload_id).with_for_update().execution_options(populate_existing=True))
        if upload is not None and upload.created_at < cutoff and session.scalar(
            select(Job.id).where(Job.upload_id == upload_id).limit(1)
        ) is None:
            _queue_upload(session, upload)
            count += 1
    return count


def remove_object(data_dir, kind, object_id):
    """Linux fd-anchored removal, never following bucket or object symlinks.

    Fail closed on platforms without race-resistant rmtree; directory naming
    checks alone do not prevent a worker from swapping symlinks during GC.
    """
    if kind not in {"jobs", "uploads"}:
        raise ValueError("Invalid cleanup object kind")
    identifier(object_id)
    if not shutil.rmtree.avoids_symlink_attacks or not hasattr(os, "O_NOFOLLOW"):
        raise RuntimeError("Race-resistant cleanup requires a supported POSIX runtime")
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    try:
        root_fd = os.open(data_dir, flags)
    except FileNotFoundError:
        return
    try:
        try:
            bucket_fd = os.open(kind, flags, dir_fd=root_fd)
        except FileNotFoundError:
            return
        try:
            try:
                mode = os.stat(object_id, dir_fd=bucket_fd, follow_symlinks=False).st_mode
            except FileNotFoundError:
                return
            if not stat.S_ISDIR(mode):
                raise ValueError("Cleanup object must be a real directory")
            shutil.rmtree(object_id, dir_fd=bucket_fd)
        finally:
            os.close(bucket_fd)
    finally:
        os.close(root_fd)


def collect_pending(settings, sessions, *, limit=100, owner_id=None):
    """Read only committed intents in new transactions, retaining failed rows.

    A crash after removal but before commit leaves an intent that is harmless
    to retry. Deleted identifiers are never reused by application creation.
    """
    with sessions() as session:
        query = select(GarbageCollection.id).order_by(GarbageCollection.created_at).limit(limit)
        if owner_id is not None:
            query = query.where(GarbageCollection.owner_id == owner_id)
        event_ids = list(session.scalars(query))
    removed = 0
    for event_id in event_ids:
        with sessions.begin() as session:
            event = session.scalar(select(GarbageCollection).where(
                GarbageCollection.id == event_id).with_for_update(skip_locked=True))
            if event is None:
                continue
            try:
                model = Job if event.kind == "jobs" else Upload if event.kind == "uploads" else None
                if model is None or session.get(model, event.object_id) is not None:
                    raise ValueError("Cleanup object remains referenced or kind is invalid")
                remove_object(settings.data_dir, event.kind, event.object_id)
            except (OSError, ValueError, RuntimeError) as exc:
                event.attempts += 1
                event.last_error = type(exc).__name__  # No sequence, token or filesystem path leakage.
            else:
                session.delete(event)
                removed += 1
    return removed


def run_cleanup(settings, sessions):
    retention_days = getattr(settings, "retention_days", None)
    if retention_days is None:
        retention_days = int(os.environ.get("PRED_EPI_RETENTION_DAYS", "30"))
    with sessions.begin() as session:
        expired = enqueue_retention(session, retention_days)
    return {"expired": expired, "removed": collect_pending(settings, sessions)}


def main():
    from ..config import Settings
    from ..db.session import session_factory
    settings = Settings.from_env()
    run_cleanup(settings, session_factory(settings.database_url))


if __name__ == "__main__":
    main()
