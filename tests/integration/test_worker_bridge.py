"""Real PostgreSQL/Celery bridge tests; subprocesses are synthetic infrastructure only.

These tests never invoke a predictor and do not establish method readiness.
"""
from dataclasses import replace
from datetime import timedelta
import hashlib
import json
import os
from pathlib import Path
import sys
import threading
import time

import pytest
from sqlalchemy import select

from app.db.models import Attempt, Job, Task, utcnow
from app.jobs import worker
from app.jobs.service import reconcile
from test_backend import environment, attempts, job, successful, upload


pytestmark = pytest.mark.skipif(os.name != "posix", reason="Trusted subprocess bridge uses Linux/POSIX process groups")


def synthetic_launcher(tmp_path, *, delay=0, child_marker=None, exit_code=0,
                       malformed=False, no_result=False, artifact=False):
    """Only trusted tests construct argv. No production fake predictor exists."""
    launches = []

    def launch(manifest, request, output):
        launches.append(manifest)
        assert list(output.iterdir()) == []
        payload = json.loads(request.read_text())
        assert set(payload) == {"job_id", "attempt_id", "method_id", "targets", "parameter_snapshot", "image_digest", "model_versions"}
        assert payload == worker.runner_request(manifest)
        assert "lease_token" not in request.read_text()
        result = json.loads(successful(manifest))
        if artifact:
            result["raw_files"] = [{"path": "raw.csv", "sha256": hashlib.sha256(b"synthetic infra\n").hexdigest(), "size_bytes": 16}]
            result["target_results"][0]["candidates"] = [{
                "method_id": manifest["method_id"], "target_id": manifest["target"]["target_id"],
                "kind": "linear", "canonical_residue_ids": [1, 2], "source": "native_interval",
                "raw_prediction_ref": "raw.csv",
            }]
        script = "import os,sys,time,subprocess\nfrom pathlib import Path\n"
        script += "assert not any(key in os.environ for key in ('PRED_EPI_TOKENS','PRED_EPI_DATABASE_URL','PRED_EPI_REDIS_URL'))\n"
        if not no_result:
            result_text = "not json" if malformed else json.dumps(result)
            script += f"Path('result.json').write_text({result_text!r})\n"
        if artifact:
            script += "Path('raw.csv').write_bytes(b'synthetic infra\\n')\n"
        if child_marker:
            child = f"import time; from pathlib import Path; time.sleep(1.5); Path({str(child_marker)!r}).write_text('escaped')"
            script += f"subprocess.Popen([sys.executable,'-c',{child!r}])\n"
        script += "Path('started').write_text('ready')\n"
        script += f"time.sleep({delay})\nsys.exit({exit_code})\n"
        executable = tmp_path / (manifest["attempt_id"] + ".py")
        executable.write_text(script)
        return worker.TrustedLaunch((sys.executable, str(executable)))

    return launch, launches


def run(environment, launcher, settings=None):
    original, sessions, client = environment
    attempt = attempts(sessions)[0]
    return worker.execute_attempt(attempt.id, attempt.token, settings=settings or original,
                                  sessions=sessions, launcher=launcher)


def state(sessions):
    with sessions() as session:
        return session.scalar(select(Task)), session.scalar(select(Job))


def wait_started(settings):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        paths = list(settings.data_dir.glob("jobs/*/*/*/output/started"))
        if paths:
            return paths[0]
        time.sleep(0.02)
    raise AssertionError("Synthetic process did not start")


def test_trusted_bridge_commits_artifacts_and_duplicate_is_ignored(environment, tmp_path):
    settings, sessions, client = environment
    job(client, upload(client))
    launch, launches = synthetic_launcher(tmp_path, artifact=True)
    assert run(environment, launch) == "committed"
    task, parent = state(sessions)
    assert task.status == "succeeded" and parent.status == "completed"
    assert task.result["raw_files"][0]["path"] == "output/raw.csv"
    assert task.result["target_results"][0]["candidates"][0]["raw_prediction_ref"] == "output/raw.csv"
    assert run(environment, launch) == "ignored"
    assert len(launches) == 1


def test_default_launcher_is_blocked_without_inference(environment):
    settings, sessions, client = environment
    job(client, upload(client))
    attempt = attempts(sessions)[0]
    assert worker.execute_attempt(attempt.id, attempt.token, settings=settings, sessions=sessions) == "failed"
    task, parent = state(sessions)
    assert task.failure_reason == worker.RUNTIME_BLOCKER
    assert task.attempt_count == 1 and task.result is None and parent.status == "failed"
    assert not list(settings.data_dir.glob("jobs/*/*/*/bridge.stdout.log"))


def test_fixed_runner_arguments_never_accept_job_commands():
    args = worker.fixed_runner_arguments({"method_id": "bepipred3", "timeout_seconds": 10,
                                          "command": "untrusted", "parameters": {"command": "untrusted"}})
    assert args == ("/usr/local/bin/python", "/app/workers/runner.py", "--request", "/input/request.json",
                    "--output", "/attempt/result.json", "--timeout", "10")
    with pytest.raises(worker.RuntimeUnavailable):
        worker.fixed_runner_arguments({"method_id": "../escape"})


@pytest.mark.parametrize("mode", ["cancel", "lease_lost", "stale_attempt", "database_failure"])
def test_bridge_kills_children_and_rejects_early_results(environment, tmp_path, monkeypatch, mode):
    settings, sessions, client = environment
    settings = replace(settings, lease_seconds=1)
    created = job(client, upload(client))
    escaped = tmp_path / "escaped-child"
    launch, _ = synthetic_launcher(tmp_path, delay=30, child_marker=escaped)
    outcomes = []
    thread = threading.Thread(target=lambda: outcomes.append(run(environment, launch, settings)))
    thread.start()
    try:
        started = wait_started(settings)
        assert (started.parent / "result.json").exists(), "result must exist before cancellation/lease loss"
        if mode == "cancel":
            response = client.post(f"/api/v1/jobs/{created['job_id']}/cancel", headers={"Authorization": "Bearer " + "a" * 40})
            assert response.status_code == 200
        elif mode == "database_failure":
            def unavailable(*args, **kwargs):
                raise ConnectionError("synthetic database interruption")
            monkeypatch.setattr(worker, "heartbeat", unavailable)
        else:
            attempt = attempts(sessions)[0]
            with sessions.begin() as session:
                session.get(Attempt, attempt.id).lease_until = utcnow() - timedelta(seconds=1)
            if mode == "stale_attempt":
                with sessions.begin() as session:
                    assert reconcile(session, settings) == 1
        thread.join(timeout=10)
        assert not thread.is_alive()
        assert outcomes == (["abandoned"] if mode in {"lease_lost", "stale_attempt"} else ["failed"])
        task, parent = state(sessions)
        assert task.result is None
        if mode == "cancel":
            assert task.status == "cancelled" and parent.status == "cancelled"
        elif mode == "stale_attempt":
            assert task.status == "queued" and task.attempt_count == 2
        time.sleep(1.6)
        assert not escaped.exists(), "descendant survived lease/cancel handling"
    finally:
        # Ensure an assertion failure never leaves a 30-second synthetic worker behind.
        for path in settings.data_dir.glob("jobs/*/*/*/output/started"):
            (path.parent.parent / "cancel.requested").write_text("cancel\n")
        thread.join(timeout=10)


def test_bridge_timeout_kills_process_group(environment, tmp_path):
    settings, sessions, client = environment
    settings = replace(settings, task_timeout_seconds=0.3)
    job(client, upload(client))
    escaped = tmp_path / "escaped-child"
    launch, _ = synthetic_launcher(tmp_path, delay=30, child_marker=escaped)
    assert run(environment, launch, settings) == "timed_out"
    task, _ = state(sessions)
    assert task.status == "timed_out" and task.result is None
    time.sleep(1.6)
    assert not escaped.exists()


def test_completed_parent_cannot_leave_child(environment, tmp_path):
    settings, sessions, client = environment
    job(client, upload(client))
    escaped = tmp_path / "escaped-child"
    launch, _ = synthetic_launcher(tmp_path, child_marker=escaped)
    assert run(environment, launch) == "committed"
    time.sleep(1.6)
    assert not escaped.exists()


@pytest.mark.parametrize("options", [{"malformed": True}, {"exit_code": 7}, {"no_result": True}])
def test_invalid_process_output_never_commits(environment, tmp_path, options):
    settings, sessions, client = environment
    job(client, upload(client))
    launch, _ = synthetic_launcher(tmp_path, **options)
    assert run(environment, launch) == "failed"
    task, _ = state(sessions)
    assert task.result is None
    assert task.status == ("queued" if options.get("no_result") else "failed")


def test_real_redis_delivery_reaches_registered_celery_task(environment, monkeypatch):
    """Run an actual Celery consumer and broker, using the safe default gate."""
    from celery.contrib.testing.worker import start_worker
    from app.jobs.dispatcher import dispatch_pending

    settings, sessions, client = environment
    created = job(client, upload(client))
    monkeypatch.setattr(worker.Settings, "from_env", classmethod(lambda cls: settings))
    app = worker.celery_app
    app.conf.broker_url = settings.redis_url
    with start_worker(app, pool="solo", concurrency=1, queues=["bepipred3"], perform_ping_check=False, shutdown_timeout=10):
        with sessions.begin() as session:
            assert dispatch_pending(session, app) == 1
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            task, parent = state(sessions)
            if task.status == "failed":
                break
            time.sleep(0.1)
        assert parent.id == created["job_id"] and parent.status == "failed"
        assert task.failure_reason == worker.RUNTIME_BLOCKER
