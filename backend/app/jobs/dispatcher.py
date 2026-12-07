"""Transactional outbox publisher. Duplicate delivery is safe via attempt fences."""
import logging
import time

from celery import Celery
from sqlalchemy import select

from ..config import Settings
from ..db.models import Attempt, Outbox, utcnow
from ..db.session import session_factory
from .cleanup import run_cleanup
from .service import reconcile

logger = logging.getLogger(__name__)


def celery_app(redis_url: str) -> Celery:
    app = Celery("pred_epi", broker=redis_url)
    app.conf.update(task_serializer="json", accept_content=["json"], result_serializer="json",
                    broker_connection_retry_on_startup=True, task_default_queue="unrouted",
                    task_acks_late=True, worker_prefetch_multiplier=1)
    return app


def dispatch_pending(session, publisher, limit=100):
    events = list(session.scalars(select(Outbox).where(Outbox.delivered_at.is_(None)).order_by(Outbox.created_at).limit(limit).with_for_update(skip_locked=True)))
    count = 0
    for event in events:
        attempt = session.get(Attempt, event.attempt_id)
        if attempt.status == "queued":
            publisher.send_task("pred_epi.execute", kwargs={"attempt_id": attempt.id, "lease_token": attempt.token},
                                queue=event.method_id, task_id=attempt.id)
            count += 1
        event.delivered_at = utcnow()
    return count


def main():
    settings = Settings.from_env()
    sessions = session_factory(settings.database_url)
    publisher = celery_app(settings.redis_url)
    next_cleanup = 0.0
    while True:
        try:
            with sessions.begin() as session:
                reconcile(session, settings)
            with sessions.begin() as session:
                dispatch_pending(session, publisher)
        except Exception as exc:
            # Never log request bodies, input sequences, tokens or database URLs.
            logger.error("Orchestrator cycle failed: %s", type(exc).__name__)
        if time.monotonic() >= next_cleanup:
            try:
                run_cleanup(settings, sessions)
            except Exception as exc:
                logger.error("Retention/cleanup cycle failed: %s", type(exc).__name__)
            next_cleanup = time.monotonic() + 60
        time.sleep(2)


if __name__ == "__main__":
    main()
