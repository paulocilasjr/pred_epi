"""Authenticated local API with ownership checks on every persisted object."""
from __future__ import annotations

import hashlib
import json
import secrets
from typing import Literal

from fastapi import Depends, FastAPI, File, Header, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, ConfigDict, Field
import redis
from sqlalchemy import delete, func, select, text

from ..config import Settings
from ..db.models import Attempt, Job, Outbox, Owner, Task, Upload, new_id
from ..db.session import session_factory
from ..jobs.artifacts import attempt_dir, upload_path, verify_artifact, write_private
from ..jobs.service import JOB_TERMINAL, cancel_job, create_job
from ..normalization import MAX_UPLOAD_BYTES, UploadValidationError, parse_upload
from ..registry import load_registry
from ..schemas import RawFile, Target, ToolResult
from .result_imports import import_router


class JobRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    upload_id: str
    target_ids: list[str] = Field(min_length=1, max_length=20)
    method_ids: list[str] = Field(min_length=1, max_length=20)
    structure_origin: Literal["experimental", "alphafold", "unknown"] = "unknown"
    parameters: dict[str, dict] = Field(default_factory=dict)


def create_app(settings: Settings) -> FastAPI:
    app = FastAPI(title="Local epitope annotation", version="0.1.0")
    from .limits import BodyLimitMiddleware
    app.add_middleware(BodyLimitMiddleware, maximum=MAX_UPLOAD_BYTES + 65536)
    sessions = session_factory(settings.database_url)
    app.state.settings = settings
    app.state.sessions = sessions

    def identity(authorization: str | None = Header(default=None)) -> str:
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(401, "Bearer authentication required")
        token = authorization[7:]
        for owner, expected in settings.tokens.items():
            if secrets.compare_digest(token, expected):
                return owner
        raise HTTPException(401, "Invalid credentials")

    app.include_router(import_router(settings, identity))

    def owned_job(session, job_id, owner, lock=False):
        statement = select(Job).where(Job.id == job_id, Job.owner_id == owner)
        if lock:
            statement = statement.with_for_update()
        job = session.scalar(statement)
        if not job:
            raise HTTPException(404, "Job not found")
        return job

    def lock_owner(session, owner):
        # Provision known identities at migration/bootstrap, not from user data.
        from sqlalchemy.dialects.postgresql import insert
        session.execute(insert(Owner).values(id=owner).on_conflict_do_nothing())
        session.scalar(select(Owner).where(Owner.id == owner).with_for_update())

    def task_rows(session, job):
        return list(session.scalars(select(Task).where(Task.job_id == job.id).order_by(Task.method_id, Task.target_id)))

    def job_payload(session, job):
        tasks = task_rows(session, job)
        counts = {state: sum(task.status == state for task in tasks) for state in ("queued", "running", "succeeded", "skipped", "failed", "cancelled", "timed_out")}
        return {"job_id": job.id, "upload_id": job.upload_id, "status": job.status,
                "structure_origin": job.structure_origin, "cancel_requested": job.cancel_requested,
                 "registry_hash": job.registry_hash, "counts": counts,
                 "tasks": [{"task_id": task.id, "method_id": task.method_id, "target_id": task.target_id,
                            "status": task.status, "attempt_count": task.attempt_count,
                            "configuration_hash": task.configuration_hash,
                            "parameters": task.parameters,
                            "failure_reason": task.failure_reason} for task in tasks]}

    def committed_evidence(session, job):
        upload = session.get(Upload, job.upload_id)
        targets = [Target.model_validate_json(json.dumps(target)) for target in upload.targets if target["target_id"] in job.target_ids]
        results = [ToolResult.model_validate_json(json.dumps(task.result)) for task in task_rows(session, job)
                   if task.result and task.status in {"succeeded", "failed", "skipped", "cancelled", "timed_out"}]
        return targets, results

    @app.get("/health/live")
    def live():
        return {"status": "ok"}

    @app.get("/health/ready")
    def ready():
        try:
            with sessions() as session:
                session.execute(text("SELECT 1"))
            redis.Redis.from_url(settings.redis_url, socket_connect_timeout=2, socket_timeout=2).ping()
            tools = load_registry(settings.registry_path)["tools"]
        except Exception:
            raise HTTPException(503, "Database, broker or registry unavailable")
        return {"status": "ok", "ready_tools": sum(tool["enabled"] and tool["status"] == "ready" for tool in tools)}

    @app.get("/api/v1/tools")
    def tools(owner=Depends(identity)):
        return load_registry(settings.registry_path)

    @app.post("/api/v1/uploads", status_code=201)
    async def upload(file: UploadFile = File(...), owner=Depends(identity)):
        data = bytearray()
        while chunk := await file.read(1024 * 1024):
            data.extend(chunk)
            if len(data) > MAX_UPLOAD_BYTES:
                raise HTTPException(413, "Maximum upload is 10 MiB")
        try:
            parsed = parse_upload(bytes(data), file.filename or "")
        except UploadValidationError as exc:
            raise HTTPException(422, str(exc))
        upload_id = new_id()
        destination = upload_path(settings.data_dir, upload_id)
        try:
            with sessions.begin() as session:
                lock_owner(session, owner)
                used = session.scalar(select(func.coalesce(func.sum(Upload.size_bytes), 0)).where(Upload.owner_id == owner))
                from ..jobs.cleanup import pending_upload_bytes
                used += pending_upload_bytes(session, owner)
                if used + len(data) > settings.max_stored_bytes:
                    raise HTTPException(429, "Owner upload storage quota reached")
                write_private(destination, bytes(data))
                session.add(Upload(id=upload_id, owner_id=owner, filename=file.filename, input_type=parsed.input_type,
                                   sha256=parsed.sha256, size_bytes=len(data), targets=[target.model_dump(mode="json") for target in parsed.targets],
                                   warnings=list(parsed.warnings)))
        except Exception:
            if destination.exists():
                destination.unlink()
            raise
        previews = [target.model_dump(mode="json", exclude={"atom_records"}) for target in parsed.targets]
        return {"upload_id": upload_id, "input_type": parsed.input_type, "sha256": parsed.sha256,
                "targets": previews, "warnings": parsed.warnings, "requires_antigen_selection": parsed.input_type == "PDB"}

    @app.post("/api/v1/jobs", status_code=202)
    def submit(request: JobRequest, owner=Depends(identity)):
        try:
            registry = load_registry(settings.registry_path)
            with sessions.begin() as session:
                lock_owner(session, owner)
                active = session.scalar(select(func.count()).select_from(Job).where(Job.owner_id == owner, Job.status.not_in(JOB_TERMINAL)))
                if active >= settings.max_active_jobs:
                    raise HTTPException(429, "Owner active job quota reached")
                uploaded = session.scalar(select(Upload).where(Upload.id == request.upload_id, Upload.owner_id == owner))
                if uploaded is None:
                    raise HTTPException(404, "Upload not found")
                if uploaded.input_type == "PDB" and "structure_origin" not in request.model_fields_set:
                    raise ValueError("Explicit PDB structure_origin is required")
                job = create_job(session, settings, owner, uploaded, request.target_ids, request.method_ids,
                                 request.structure_origin, request.parameters, registry)
                session.flush()
                payload = job_payload(session, job)
            return payload
        except ValueError as exc:
            raise HTTPException(422, str(exc))

    @app.get("/api/v1/jobs/{job_id}")
    def get_job(job_id: str, owner=Depends(identity)):
        with sessions() as session:
            return job_payload(session, owned_job(session, job_id, owner))

    @app.post("/api/v1/jobs/{job_id}/cancel")
    def cancel(job_id: str, owner=Depends(identity)):
        with sessions.begin() as session:
            job = owned_job(session, job_id, owner, lock=True)
            cancel_job(session, settings, job)
            session.flush()
            return job_payload(session, job)

    @app.get("/api/v1/jobs/{job_id}/results")
    def results(job_id: str, view: Literal["exact", "coverage"] = "exact", offset: int = Query(0, ge=0),
                limit: int = Query(100, ge=1, le=1000), owner=Depends(identity)):
        with sessions() as session:
            job = owned_job(session, job_id, owner)
            targets, outputs = committed_evidence(session, job)
            from .reports import build_report, page_report
            report = build_report(outputs, targets, view=view, method_families={tool["id"]: tool["family"] for tool in job.registry_snapshot["tools"]})
            return {**page_report(report, offset, limit), "job": job_payload(session, job)}

    @app.get("/api/v1/jobs/{job_id}/download")
    def download(job_id: str, format: Literal["csv", "tsv", "json", "residue_tsv"] = "csv",
                 view: Literal["exact", "coverage"] = "exact", owner=Depends(identity)):
        with sessions() as session:
            job = owned_job(session, job_id, owner)
            targets, outputs = committed_evidence(session, job)
            from .reports import build_report, export_report, export_residues
            report = build_report(outputs, targets, view=view, method_families={tool["id"]: tool["family"] for tool in job.registry_snapshot["tools"]})
            if format == "json":
                audit = {"job": job_payload(session, job), "registry_snapshot": job.registry_snapshot,
                         "targets": [target.model_dump(mode="json") for target in targets],
                         "tool_results": [output.model_dump(mode="json") for output in outputs], "report": report}
                content, media = json.dumps(audit, allow_nan=False), "application/json"
            elif format == "residue_tsv":
                content, media = export_residues(outputs, targets), "text/tab-separated-values"
            else:
                content, media = export_report(outputs, targets, view=view, format=format), "text/csv" if format == "csv" else "text/tab-separated-values"
            return Response(content, media_type=media, headers={"Content-Disposition": f'attachment; filename="{job.id}-{view}.{format}"'})

    @app.get("/api/v1/jobs/{job_id}/artifacts")
    def artifacts(job_id: str, owner=Depends(identity)):
        with sessions() as session:
            job = owned_job(session, job_id, owner)
            manifest = []
            for task in task_rows(session, job):
                if task.result:
                    for index, raw in enumerate(task.result["raw_files"]):
                        manifest.append({**raw, "artifact_id": f"{task.id}:{index}", "task_id": task.id})
            return {"artifacts": manifest}

    @app.get("/api/v1/jobs/{job_id}/artifacts/{artifact_id}")
    def artifact(job_id: str, artifact_id: str, owner=Depends(identity)):
        with sessions() as session:
            job = owned_job(session, job_id, owner)
            try:
                task_id, index = artifact_id.split(":")
                task = next(task for task in task_rows(session, job) if task.id == task_id and task.result)
                if not index.isdecimal():
                    raise ValueError("Invalid artifact index")
                raw = RawFile.model_validate(task.result["raw_files"][int(index)])
                directory = attempt_dir(settings.data_dir, job.id, task.id, task.current_attempt_id)
                path = verify_artifact(directory, raw)
            except (ValueError, StopIteration, IndexError, OSError):
                raise HTTPException(404, "Artifact not found or integrity check failed")
            return FileResponse(path, filename=path.name, media_type="application/octet-stream")

    @app.delete("/api/v1/jobs/{job_id}", status_code=204)
    def delete_job(job_id: str, owner=Depends(identity)):
        with sessions.begin() as session:
            lock_owner(session, owner)
            job = owned_job(session, job_id, owner, lock=True)
            from ..jobs.cleanup import queue_job_deletion
            try:
                queue_job_deletion(session, job)
            except ValueError as exc:
                raise HTTPException(409, str(exc))
        # Only committed tombstones authorize physical deletion. Failed removal
        # remains durable for the periodic collector, without resurrecting jobs.
        from ..jobs.cleanup import collect_pending
        collect_pending(settings, sessions, owner_id=owner)
        return Response(status_code=204)

    return app
