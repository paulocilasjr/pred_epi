"""Final boundary regressions against disposable PostgreSQL and Redis.

Synthetic state-machine results are not predictor inference evidence.
"""
import json

import pytest
from sqlalchemy import select

from app.db.models import Job, Outbox, Task, Upload
from app.jobs.dispatcher import celery_app, dispatch_pending
from test_backend import environment, job, upload


@pytest.mark.parametrize("method,suffix", [
    ("GET", ""), ("GET", "/results"),
    ("GET", "/download?format=csv"), ("GET", "/download?format=tsv"),
    ("GET", "/download?format=json"), ("GET", "/download?format=residue_tsv"),
    ("GET", "/artifacts"), ("GET", "/artifacts/unknown:0"),
    ("POST", "/cancel"), ("DELETE", ""),
])
def test_every_job_boundary_denies_other_owner(environment, method, suffix):
    settings, sessions, client = environment
    created = job(client, upload(client))
    response = client.request(method, f"/api/v1/jobs/{created['job_id']}{suffix}",
                              headers={"Authorization": "Bearer " + "b" * 40})
    assert response.status_code == 404
    assert response.json() == {"detail": "Job not found"}
    with sessions() as session:
        persisted = session.get(Job, created["job_id"])
        assert persisted.status == "queued" and not persisted.cancel_requested


@pytest.mark.parametrize("filename,payload", [
    ("bad.fa", b">x\nACD\x00E\n"),
    ("bad.txt", b">x\nACDE\n"),
    ("bad.pdb", b">x\nACDE\n"),
    ("empty.fa", b""),
])
def test_invalid_uploads_leave_no_persisted_record(environment, filename, payload):
    settings, sessions, client = environment
    response = client.post("/api/v1/uploads", headers={"Authorization": "Bearer " + "a" * 40},
                           files={"file": (filename, payload)})
    assert response.status_code == 422
    with sessions() as session:
        assert session.scalar(select(Upload)) is None
    assert not list(settings.data_dir.glob("uploads/*/original"))


def test_oversized_upload_rejected_before_persistence(environment):
    settings, sessions, client = environment
    response = client.post("/api/v1/uploads", headers={"Authorization": "Bearer " + "a" * 40},
                           files={"file": ("large.fa", b">x\n" + b"A" * (10 * 1024 * 1024))})
    assert response.status_code == 413
    with sessions() as session:
        assert session.scalar(select(Upload)) is None
    assert not list(settings.data_dir.glob("uploads/*/original"))


def test_command_override_rejected_with_transaction_rollback(environment):
    settings, sessions, client = environment
    uploaded = upload(client)
    response = client.post("/api/v1/jobs", headers={"Authorization": "Bearer " + "a" * 40}, json={
        "upload_id": uploaded["upload_id"], "target_ids": [uploaded["targets"][0]["target_id"]],
        "method_ids": ["bepipred3"], "parameters": {"bepipred3": {"command": "sh -c unwanted"}},
    })
    assert response.status_code == 422
    with sessions() as session:
        assert session.scalar(select(Job)) is None
        assert session.scalar(select(Task)) is None
        assert session.scalar(select(Outbox)) is None


def test_broker_publish_failure_retains_outbox_for_retry(environment):
    settings, sessions, client = environment
    job(client, upload(client))

    class FailedPublisher:
        def send_task(self, *args, **kwargs):
            raise ConnectionError("synthetic broker publication failure")

    with pytest.raises(ConnectionError):
        with sessions.begin() as session:
            dispatch_pending(session, FailedPublisher())
    with sessions() as session:
        assert session.scalar(select(Outbox)).delivered_at is None
    with sessions.begin() as session:
        assert dispatch_pending(session, celery_app(settings.redis_url)) == 1
    with sessions() as session:
        assert session.scalar(select(Outbox)).delivered_at is not None


def test_all_production_methods_remain_blocked(environment):
    settings, sessions, client = environment
    from test_backend import ROOT
    production = json.loads((ROOT / "registry/tools.yaml").read_text())
    assert len(production["tools"]) == 20
    assert not any(tool["enabled"] or tool["status"] == "ready" for tool in production["tools"])
    settings.registry_path.write_text(json.dumps(production))
    assert client.get("/health/ready").json()["ready_tools"] == 0
    uploaded = upload(client)
    for tool in production["tools"]:
        response = client.post("/api/v1/jobs", headers={"Authorization": "Bearer " + "a" * 40}, json={
            "upload_id": uploaded["upload_id"], "target_ids": [uploaded["targets"][0]["target_id"]],
            "method_ids": [tool["id"]],
        })
        assert response.status_code == 422
    with sessions() as session:
        assert session.scalar(select(Job)) is None
