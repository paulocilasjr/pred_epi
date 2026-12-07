"""Real PostgreSQL/Redis integration. Synthetic worker outputs test state only."""
import copy
from datetime import timedelta
import json
import os
from pathlib import Path

from fastapi.testclient import TestClient
import pytest
import redis
from sqlalchemy import select, text

from app.api.routes import create_app
from app.config import Settings
from app.db.models import Attempt, Job, Outbox, Task, utcnow
from app.db.session import session_factory
from app.jobs.dispatcher import celery_app, dispatch_pending
from app.jobs.service import fail_attempt, finish_attempt, heartbeat, reconcile, start_attempt
from app.schemas import TargetResult, ToolResult

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def environment(tmp_path):
    url = os.environ.get("PRED_EPI_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set PRED_EPI_TEST_DATABASE_URL to disposable migrated PostgreSQL")
    if "pred_epi_test" not in url:
        raise RuntimeError("Integration test database must be named pred_epi_test")
    registry = json.loads((ROOT / "registry/tools.yaml").read_text())
    # Test-only ready entry; never written to production registry or counted as inference.
    tool = copy.deepcopy(next(tool for tool in registry["tools"] if tool["id"] == "bepipred3"))
    tool.update(enabled=True, status="ready", license_status="verified", last_smoke_test={"synthetic_state_test": True},
                image_digest="sha256:" + "b" * 64, model_hashes={})
    registry["tools"] = [tool]
    registry_path = tmp_path / "test-registry.json"
    registry_path.write_text(json.dumps(registry))
    settings = Settings(database_url=url, redis_url=os.environ.get("PRED_EPI_TEST_REDIS_URL", "redis://127.0.0.1:56379/14"),
                        data_dir=tmp_path / "data", registry_path=registry_path, tokens={"alice": "a" * 40, "bob": "b" * 40})
    sessions = session_factory(url)
    with sessions.begin() as session:
        session.execute(text("TRUNCATE dispatch_outbox, attempts, tasks, jobs, uploads, owners CASCADE"))
    broker = redis.Redis.from_url(settings.redis_url)
    broker.flushdb()
    client = TestClient(create_app(settings))
    return settings, sessions, client


def upload(client, token="a" * 40, sequence=b">x\nACDE\n"):
    response = client.post("/api/v1/uploads", headers={"Authorization": "Bearer " + token}, files={"file": ("input.fa", sequence)})
    assert response.status_code == 201, response.text
    return response.json()


def job(client, uploaded, token="a" * 40):
    response = client.post("/api/v1/jobs", headers={"Authorization": "Bearer " + token}, json={"upload_id": uploaded["upload_id"],
        "target_ids": [target["target_id"] for target in uploaded["targets"]], "method_ids": ["bepipred3"]})
    assert response.status_code == 202, response.text
    return response.json()


def attempts(sessions):
    with sessions() as session:
        return list(session.scalars(select(Attempt).order_by(Attempt.created_at)))


def successful(manifest):
    return ToolResult(job_id=manifest["job_id"], method_id=manifest["method_id"], status="succeeded",
        target_results=(TargetResult(target_id=manifest["target"]["target_id"], status="succeeded"),),
        parameter_snapshot=manifest["parameters"], elapsed_seconds=0.1, image_digest=manifest["tool"]["image_digest"], model_versions={}).model_dump_json()


def test_auth_owner_upload_and_real_health(environment):
    settings, sessions, client = environment
    assert client.get("/health/ready").status_code == 200
    assert client.get("/api/v1/tools").status_code == 401
    uploaded = upload(client)
    response = client.post("/api/v1/jobs", headers={"Authorization": "Bearer " + "b" * 40}, json={"upload_id": uploaded["upload_id"],
        "target_ids": [uploaded["targets"][0]["target_id"]], "method_ids": ["bepipred3"]})
    assert response.status_code == 404
    created = job(client, uploaded)
    assert client.get(f"/api/v1/jobs/{created['job_id']}", headers={"Authorization": "Bearer " + "b" * 40}).status_code == 404
    assert (settings.data_dir / "uploads" / uploaded["upload_id"] / "original").read_bytes() == b">x\nACDE\n"


def test_real_redis_outbox_and_duplicate_start_completion(environment):
    settings, sessions, client = environment
    created = job(client, upload(client))
    with sessions.begin() as session:
        assert dispatch_pending(session, celery_app(settings.redis_url)) == 1
    broker = redis.Redis.from_url(settings.redis_url)
    assert broker.llen("bepipred3") == 1
    attempt = attempts(sessions)[0]
    with sessions.begin() as session:
        manifest = start_attempt(session, settings, attempt.id, attempt.token)
    with sessions.begin() as session:
        assert start_attempt(session, settings, attempt.id, attempt.token) is None
        assert heartbeat(session, settings, attempt.id, attempt.token)
    with sessions.begin() as session:
        assert finish_attempt(session, settings, attempt.id, attempt.token, successful(manifest))
    with sessions.begin() as session:
        assert not finish_attempt(session, settings, attempt.id, attempt.token, successful(manifest))
    status = client.get(f"/api/v1/jobs/{created['job_id']}", headers={"Authorization": "Bearer " + "a" * 40}).json()
    assert status["status"] == "completed" and status["counts"]["succeeded"] == 1


def test_worker_lease_recovery_fences_stale_attempt(environment):
    settings, sessions, client = environment
    job(client, upload(client))
    old = attempts(sessions)[0]
    with sessions.begin() as session:
        manifest = start_attempt(session, settings, old.id, old.token)
    with sessions.begin() as session:
        session.get(Attempt, old.id).lease_until = utcnow() - timedelta(seconds=1)
    with sessions.begin() as session:
        assert reconcile(session, settings) == 1
    with sessions.begin() as session:
        with pytest.raises(ValueError, match="Stale"):
            finish_attempt(session, settings, old.id, old.token, successful(manifest))
    latest = attempts(sessions)[-1]
    assert latest.id != old.id
    with sessions.begin() as session:
        new_manifest = start_attempt(session, settings, latest.id, latest.token)
        assert new_manifest["attempt_dir"] != manifest["attempt_dir"]
    with sessions.begin() as session:
        fail_attempt(session, settings, latest.id, latest.token, "worker lost", infrastructure=True)
    with sessions() as session:
        assert session.get(Job, manifest["job_id"]).status == "failed"
        assert session.scalar(select(Task)).attempt_count == 2


def test_cancel_queued_and_running_has_marker(environment):
    settings, sessions, client = environment
    created = job(client, upload(client, sequence=b">x\nACD\n>y\nEFG\n"))
    first, second = attempts(sessions)
    with sessions.begin() as session:
        manifest = start_attempt(session, settings, first.id, first.token)
    response = client.post(f"/api/v1/jobs/{created['job_id']}/cancel", headers={"Authorization": "Bearer " + "a" * 40})
    assert response.status_code == 200
    assert (Path(manifest["attempt_dir"]) / "cancel.requested").exists()
    with sessions.begin() as session:
        assert not heartbeat(session, settings, first.id, first.token)
        assert not finish_attempt(session, settings, first.id, first.token, successful(manifest))
    with sessions() as session:
        assert session.get(Job, created["job_id"]).status == "cancelled"
        assert session.get(Attempt, second.id).status == "cancelled"


def test_malformed_completion_rejected_without_committing(environment):
    settings, sessions, client = environment
    job(client, upload(client))
    attempt = attempts(sessions)[0]
    with sessions.begin() as session:
        manifest = start_attempt(session, settings, attempt.id, attempt.token)
    payload = json.loads(successful(manifest))
    payload["target_results"][0]["target_id"] = "wrong"
    with sessions.begin() as session:
        with pytest.raises(ValueError, match="unknown target"):
            finish_attempt(session, settings, attempt.id, attempt.token, json.dumps(payload))
    with sessions() as session:
        assert session.get(Attempt, attempt.id).status == "running"
        assert session.scalar(select(Task)).result is None


def test_partial_failure_and_timeout(environment):
    settings, sessions, client = environment
    created = job(client, upload(client, sequence=b">x\nACD\n>y\nEFG\n"))
    first, second = attempts(sessions)
    with sessions.begin() as session:
        manifest = start_attempt(session, settings, first.id, first.token)
    with sessions.begin() as session:
        finish_attempt(session, settings, first.id, first.token, successful(manifest))
    with sessions.begin() as session:
        start_attempt(session, settings, second.id, second.token)
    with sessions.begin() as session:
        fail_attempt(session, settings, second.id, second.token, "deadline", timed_out=True)
    with sessions() as session:
        assert session.get(Job, created["job_id"]).status == "partial_success"


def test_start_recovers_files_after_transaction_rollback(environment):
    settings, sessions, client = environment
    job(client, upload(client))
    attempt = attempts(sessions)[0]
    with pytest.raises(RuntimeError):
        with sessions.begin() as session:
            manifest = start_attempt(session, settings, attempt.id, attempt.token)
            raise RuntimeError("simulate crash before database commit")
    assert (Path(manifest["attempt_dir"]) / "manifest.json").exists()
    with sessions.begin() as session:
        recovered = start_attempt(session, settings, attempt.id, attempt.token)
    assert recovered == manifest


def test_old_queued_delivery_is_republished(environment):
    settings, sessions, client = environment
    job(client, upload(client))
    with sessions.begin() as session:
        dispatch_pending(session, celery_app(settings.redis_url))
        session.scalar(select(Outbox)).delivered_at = utcnow() - timedelta(seconds=settings.lease_seconds + 1)
    with sessions.begin() as session:
        assert reconcile(session, settings) == 1
    with sessions.begin() as session:
        assert dispatch_pending(session, celery_app(settings.redis_url)) == 1
    assert redis.Redis.from_url(settings.redis_url).llen("bepipred3") == 2


def test_concurrent_completion_is_idempotent(environment):
    from concurrent.futures import ThreadPoolExecutor
    settings, sessions, client = environment
    job(client, upload(client))
    attempt = attempts(sessions)[0]
    with sessions.begin() as session:
        manifest = start_attempt(session, settings, attempt.id, attempt.token)
    def complete():
        with sessions.begin() as session:
            return finish_attempt(session, settings, attempt.id, attempt.token, successful(manifest))
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(lambda _: complete(), range(2)))
    assert sorted(outcomes) == [False, True]


def test_results_exports_artifact_allowlist_and_tamper(environment):
    import hashlib
    from app.schemas import Candidate, RawFile
    settings, sessions, client = environment
    created = job(client, upload(client, sequence=b">=formula\nACDE\n"))
    attempt = attempts(sessions)[0]
    with sessions.begin() as session:
        manifest = start_attempt(session, settings, attempt.id, attempt.token)
    raw = Path(manifest["attempt_dir"]) / "raw.csv"
    raw.write_bytes(b"upstream fixture\n")
    output = ToolResult.model_validate_json(successful(manifest))
    data = output.model_dump()
    data["raw_files"] = (RawFile(path="raw.csv", sha256=hashlib.sha256(raw.read_bytes()).hexdigest(), size_bytes=raw.stat().st_size),)
    data["target_results"] = (TargetResult(target_id=manifest["target"]["target_id"], status="succeeded", candidates=(Candidate(
        method_id="bepipred3", target_id=manifest["target"]["target_id"], kind="linear", canonical_residue_ids=(1, 2),
        source="native_interval", raw_prediction_ref="raw.csv"),)),)
    with sessions.begin() as session:
        finish_attempt(session, settings, attempt.id, attempt.token, ToolResult.model_validate(data).model_dump_json())
    headers = {"Authorization": "Bearer " + "a" * 40}
    base = f"/api/v1/jobs/{created['job_id']}"
    report = client.get(base + "/results", headers=headers)
    assert report.status_code == 200, report.text
    assert len(report.json()["columns"]) == 2 and len(report.json()["rows"]) == 1
    for format in ("csv", "tsv", "json", "residue_tsv"):
        exported = client.get(base + f"/download?format={format}", headers=headers)
        assert exported.status_code == 200, exported.text
        if format == "csv":
            assert "'=formula" in exported.text
    artifacts = client.get(base + "/artifacts", headers=headers).json()["artifacts"]
    artifact_url = base + "/artifacts/" + artifacts[0]["artifact_id"]
    assert client.get(artifact_url, headers=headers).content == b"upstream fixture\n"
    assert client.get(artifact_url, headers={"Authorization": "Bearer " + "b" * 40}).status_code == 404
    raw.write_bytes(b"tampered\n")
    assert client.get(artifact_url, headers=headers).status_code == 404


def test_production_registry_cannot_submit_blocked_predictors(environment):
    settings, sessions, client = environment
    settings.registry_path.write_bytes((ROOT / "registry/tools.yaml").read_bytes())
    uploaded = upload(client)
    response = client.post("/api/v1/jobs", headers={"Authorization": "Bearer " + "a" * 40}, json={
        "upload_id": uploaded["upload_id"], "target_ids": [uploaded["targets"][0]["target_id"]], "method_ids": ["bepipred3"]})
    assert response.status_code == 422 and "not verified ready" in response.text
    with sessions() as session:
        assert session.scalar(select(Job)) is None


def test_empty_success_results_differ_from_no_success(environment):
    settings, sessions, client = environment
    created = job(client, upload(client))
    headers = {"Authorization": "Bearer " + "a" * 40}
    url = f"/api/v1/jobs/{created['job_id']}/results"
    assert client.get(url, headers=headers).json()["state"] == "no_success"
    attempt = attempts(sessions)[0]
    with sessions.begin() as session:
        manifest = start_attempt(session, settings, attempt.id, attempt.token)
    with sessions.begin() as session:
        finish_attempt(session, settings, attempt.id, attempt.token, successful(manifest))
    assert client.get(url, headers=headers).json()["state"] == "no_candidates"


def test_delete_requires_terminal_and_owner(environment):
    settings, sessions, client = environment
    uploaded = upload(client)
    created = job(client, uploaded)
    headers = {"Authorization": "Bearer " + "a" * 40}
    assert client.delete(f"/api/v1/jobs/{created['job_id']}", headers=headers).status_code == 409
    client.post(f"/api/v1/jobs/{created['job_id']}/cancel", headers=headers)
    assert client.delete(f"/api/v1/jobs/{created['job_id']}", headers=headers).status_code == 204
    assert not (settings.data_dir / "uploads" / uploaded["upload_id"] / "original").exists()
