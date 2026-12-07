from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.jobs import dispatcher


def test_orchestrator_calls_cleanup_outside_dispatch_transaction(monkeypatch):
    settings = SimpleNamespace(database_url="test", redis_url="test")
    sessions = Mock()
    sessions.begin.side_effect = lambda: nullcontext(object())
    monkeypatch.setattr(dispatcher.Settings, "from_env", lambda: settings)
    monkeypatch.setattr(dispatcher, "session_factory", lambda _: sessions)
    monkeypatch.setattr(dispatcher, "celery_app", lambda _: object())
    monkeypatch.setattr(dispatcher, "reconcile", Mock())
    monkeypatch.setattr(dispatcher, "dispatch_pending", Mock())
    cleanup = Mock()
    monkeypatch.setattr(dispatcher, "run_cleanup", cleanup)
    monkeypatch.setattr(dispatcher.time, "monotonic", lambda: 100.0)

    def end_test(_):
        raise KeyboardInterrupt

    monkeypatch.setattr(dispatcher.time, "sleep", end_test)
    with pytest.raises(KeyboardInterrupt):
        dispatcher.main()
    cleanup.assert_called_once_with(settings, sessions)


def test_cleanup_failure_does_not_crash_dispatch_loop(monkeypatch):
    settings = SimpleNamespace(database_url="test", redis_url="test")
    sessions = Mock()
    sessions.begin.side_effect = lambda: nullcontext(object())
    monkeypatch.setattr(dispatcher.Settings, "from_env", lambda: settings)
    monkeypatch.setattr(dispatcher, "session_factory", lambda _: sessions)
    monkeypatch.setattr(dispatcher, "celery_app", lambda _: object())
    monkeypatch.setattr(dispatcher, "reconcile", Mock())
    dispatch = Mock()
    monkeypatch.setattr(dispatcher, "dispatch_pending", dispatch)
    monkeypatch.setattr(dispatcher, "run_cleanup", Mock(side_effect=ValueError("invalid configuration")))
    monkeypatch.setattr(dispatcher.time, "monotonic", lambda: 100.0)

    def end_test(_):
        raise KeyboardInterrupt

    monkeypatch.setattr(dispatcher.time, "sleep", end_test)
    with pytest.raises(KeyboardInterrupt):
        dispatcher.main()
    dispatch.assert_called_once()
