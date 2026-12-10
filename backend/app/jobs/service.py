"""Transactional scheduling, fenced leases, validated commits and reconciliation."""
from datetime import timedelta
import json
import secrets

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import Settings
from ..db.models import Attempt, Job, Outbox, Task, Upload, new_id, utcnow
from ..normalization.translation import for_tool
from ..registry import canonical_hash, parameters_for
from ..schemas import Target, ToolResult, validate_tool_result
from .artifacts import attempt_dir, verify_artifact, write_private

TERMINAL = {"succeeded", "failed", "skipped", "cancelled", "timed_out"}
JOB_TERMINAL = {"completed", "partial_success", "failed", "cancelled"}


def decoded_target(upload: Upload, target_id: str) -> Target:
    for target in upload.targets:
        if target["target_id"] == target_id:
            return Target.model_validate_json(json.dumps(target))
    raise ValueError("Target does not belong to upload")


def enqueue_attempt(session: Session, task: Task) -> Attempt:
    session.flush()
    attempt = Attempt(id=new_id(), task_id=task.id, token=secrets.token_hex(32), status="queued")
    session.add(attempt)
    session.flush()
    task.current_attempt_id = attempt.id
    task.attempt_count += 1
    task.status = "queued"
    session.add(Outbox(id=new_id(), attempt_id=attempt.id, method_id=task.method_id))
    return attempt


def create_job(session: Session, settings: Settings, owner_id: str, upload: Upload,
               target_ids: list[str], method_ids: list[str], origin: str, parameters: dict, registry: dict) -> Job:
    if not target_ids or len(set(target_ids)) != len(target_ids) or not method_ids or len(set(method_ids)) != len(method_ids):
        raise ValueError("Select unique nonempty target and method lists")
    if upload.owner_id != owner_id:
        raise ValueError("Upload ownership mismatch")
    if upload.input_type == "PDB" and origin not in {"experimental", "alphafold", "unknown"}:
        raise ValueError("PDB jobs require explicit structure origin")
    available = {tool["id"]: tool for tool in registry["tools"]}
    selected = []
    for method_id in method_ids:
        tool = available.get(method_id)
        if not tool or not tool.get("enabled") or tool.get("status") != "ready":
            raise ValueError(f"Method {method_id} is not verified ready and enabled")
        selected.append(tool)
    if set(parameters) - set(method_ids):
        raise ValueError("Parameters contain an unselected method")
    targets = [decoded_target(upload, target_id) for target_id in target_ids]
    snapshot = {"schema_version": 1, "tools": selected}
    job = Job(id=new_id(), owner_id=owner_id, upload_id=upload.id, status="queued", structure_origin=origin,
              target_ids=target_ids, registry_snapshot=snapshot, registry_hash=canonical_hash(snapshot))
    session.add(job)
    session.flush()
    ready_count = 0
    for tool in selected:
        resolved = parameters_for(tool, parameters.get(tool["id"], {}))
        for target in targets:
            reason = None
            input_types = {value.upper() for value in tool["input_types"]}
            kind = "PDB" if upload.input_type == "PDB" and "PDB" in input_types else "FASTA"
            if kind not in input_types:
                reason = "Method is incompatible with this input type"
            if kind == "PDB" and tool["id"] == "discotope3" and origin == "unknown":
                reason = "DiscoTope requires declared experimental or AlphaFold structure origin"
            limit = tool.get("limits", {}).get("max_residues")
            if limit is not None and len(target.sequence) > limit:
                reason = "Target exceeds verified method residue limit"
            if not reason:
                try:
                    for_tool(target, kind)
                except ValueError as exc:
                    reason = str(exc)
            config = {"registry_hash": job.registry_hash, "method": tool, "parameters": resolved,
                      "target_id": target.target_id, "input_kind": kind, "structure_origin": origin}
            task = Task(id=new_id(), job_id=job.id, method_id=tool["id"], target_id=target.target_id,
                        status="skipped" if reason else "queued", parameters={**resolved, "_input_kind": kind},
                        configuration_hash=canonical_hash(config), attempt_count=0, failure_reason=reason)
            session.add(task)
            if not reason:
                enqueue_attempt(session, task)
                ready_count += 1
    if not ready_count:
        raise ValueError("No compatible verified predictor can run on the selected targets")
    return job


def locked_context(session: Session, attempt_id: str, token: str):
    attempt = session.get(Attempt, attempt_id)
    if attempt is None or not secrets.compare_digest(attempt.token, token):
        raise ValueError("Unknown attempt or invalid lease token")
    task = session.get(Task, attempt.task_id)
    # All mutation paths lock job -> task -> attempt, including cancellation.
    job = session.scalar(select(Job).where(Job.id == task.job_id).with_for_update().execution_options(populate_existing=True))
    task = session.scalar(select(Task).where(Task.id == task.id).with_for_update().execution_options(populate_existing=True))
    attempt = session.scalar(select(Attempt).where(Attempt.id == attempt_id).with_for_update().execution_options(populate_existing=True))
    if task.current_attempt_id != attempt.id:
        raise ValueError("Stale attempt cannot mutate current task")
    return attempt, task, job


def start_attempt(session: Session, settings: Settings, attempt_id: str, lease_token: str) -> dict | None:
    attempt, task, job = locked_context(session, attempt_id, lease_token)
    if attempt.status != "queued" or task.status != "queued" or job.cancel_requested:
        return None
    now = utcnow()
    attempt.status = task.status = "running"
    attempt.started_at = attempt.heartbeat_at = now
    attempt.lease_until = now + timedelta(seconds=settings.lease_seconds)
    job.status = "running"
    job.updated_at = now
    upload = session.get(Upload, job.upload_id)
    target = decoded_target(upload, task.target_id)
    tool = next(tool for tool in job.registry_snapshot["tools"] if tool["id"] == task.method_id)
    normalized = for_tool(target, task.parameters["_input_kind"])
    directory = attempt_dir(settings.data_dir, job.id, task.id, attempt.id)
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    extension = "pdb" if normalized.kind == "PDB" else "fasta"
    write_private(directory / f"input.{extension}", normalized.text.encode(), same_content_ok=True)
    manifest = {"job_id": job.id, "task_id": task.id, "attempt_id": attempt.id, "method_id": task.method_id,
                "configuration_hash": task.configuration_hash, "target": target.model_dump(mode="json"),
                "translation": normalized.model_dump(mode="json", exclude={"text"}), "tool": tool,
                "parameters": {key: value for key, value in task.parameters.items() if not key.startswith("_")},
                "structure_origin": job.structure_origin, "input_file": f"input.{extension}",
                "timeout_seconds": settings.task_timeout_seconds}
    write_private(directory / "manifest.json", json.dumps(manifest, sort_keys=True).encode(), same_content_ok=True)
    return {**manifest, "attempt_dir": str(directory)}


def mark_process_stopped(session: Session, attempt_id: str) -> None:
    """Record that no process of this attempt remains. Call only after verified reaping."""
    attempt = session.scalar(select(Attempt).where(Attempt.id == attempt_id).with_for_update())
    if attempt is not None and attempt.process_stopped_at is None:
        attempt.process_stopped_at = utcnow()


def heartbeat(session: Session, settings: Settings, attempt_id: str, lease_token: str) -> bool:
    attempt, task, job = locked_context(session, attempt_id, lease_token)
    if attempt.status != "running" or task.status != "running" or job.cancel_requested:
        return False
    now = utcnow()
    if attempt.lease_until is None or attempt.lease_until < now:
        return False
    attempt.heartbeat_at = now
    attempt.lease_until = now + timedelta(seconds=settings.lease_seconds)
    return True


def aggregate_state(session: Session, job: Job) -> None:
    session.flush()
    tasks = list(session.scalars(select(Task).where(Task.job_id == job.id)))
    if not tasks or any(task.status not in TERMINAL for task in tasks):
        return
    job.status = "aggregating"
    successes = sum(task.status == "succeeded" for task in tasks)
    if job.cancel_requested:
        job.status = "cancelled"
    elif successes == len(tasks):
        job.status = "completed"
    elif successes:
        job.status = "partial_success"
    else:
        job.status = "failed"
    job.updated_at = utcnow()


def validate_call_provenance(result: ToolResult, tool: dict) -> None:
    """Residue-level provenance must identify the source pinned for this task."""
    revision = tool.get("revision")
    threshold_rule = tool.get("threshold_rule") or {}
    threshold_id = threshold_rule.get("id") if isinstance(threshold_rule, dict) else None
    for target_result in result.target_results:
        for call in target_result.residue_calls:
            if revision is not None and call.method_version != revision:
                raise ValueError("Residue method version differs from frozen source revision")
            if threshold_id is not None and call.threshold_config_id != threshold_id:
                raise ValueError("Residue threshold identity differs from frozen threshold rule")


def finish_attempt(session: Session, settings: Settings, attempt_id: str, lease_token: str, result_json: str) -> bool:
    attempt, task, job = locked_context(session, attempt_id, lease_token)
    if attempt.status in TERMINAL:
        return False
    if attempt.status != "running" or attempt.lease_until is None or attempt.lease_until < utcnow():
        raise ValueError("Attempt has no live lease")
    if job.cancel_requested:
        attempt.status = task.status = "cancelled"
        task.failure_reason = "Cancellation requested"
        attempt.finished_at = utcnow()
        aggregate_state(session, job)
        return False
    result = ToolResult.model_validate_json(result_json)
    upload = session.get(Upload, job.upload_id)
    target = decoded_target(upload, task.target_id)
    validate_tool_result(result, [target], expected_job_id=job.id, expected_method_id=task.method_id,
                         require_observed=task.parameters["_input_kind"] == "PDB")
    if result.status == "succeeded" and {part.target_id for part in result.target_results} != {task.target_id}:
        raise ValueError("Success must explicitly cover the assigned target, including empty results")
    tool = next(tool for tool in job.registry_snapshot["tools"] if tool["id"] == task.method_id)
    validate_call_provenance(result, tool)
    if result.image_digest != tool["image_digest"] or result.model_versions != tool.get("model_hashes", {}):
        raise ValueError("Worker image/model identity differs from frozen registry")
    expected_parameters = {key: value for key, value in task.parameters.items() if not key.startswith("_")}
    if result.parameter_snapshot != expected_parameters:
        raise ValueError("Worker parameter snapshot differs from assigned configuration")
    directory = attempt_dir(settings.data_dir, job.id, task.id, attempt.id)
    if sum(manifest.size_bytes for manifest in result.raw_files) > settings.max_stored_bytes:
        raise ValueError("Worker artifacts exceed configured storage quota")
    for manifest in result.raw_files:
        verify_artifact(directory, manifest)
    task.result = result.model_dump(mode="json")
    task.status = attempt.status = result.status
    task.failure_reason = result.failure_reason
    attempt.finished_at = utcnow()
    aggregate_state(session, job)
    return True


def fail_attempt(session: Session, settings: Settings, attempt_id: str, lease_token: str, reason: str,
                 *, infrastructure: bool = False, timed_out: bool = False) -> None:
    attempt, task, job = locked_context(session, attempt_id, lease_token)
    if attempt.status in TERMINAL:
        return
    attempt.status = "timed_out" if timed_out else "failed"
    attempt.finished_at = utcnow()
    marker = attempt_dir(settings.data_dir, job.id, task.id, attempt.id) / "cancel.requested"
    write_private(marker, b"cancel\n", same_content_ok=True)
    task.failure_reason = reason[:2000]
    if job.cancel_requested:
        task.status = "cancelled"
    elif infrastructure and task.attempt_count < settings.max_attempts:
        enqueue_attempt(session, task)
    else:
        task.status = attempt.status
    aggregate_state(session, job)


def cancel_job(session: Session, settings: Settings, job: Job) -> None:
    if job.status in JOB_TERMINAL:
        return
    job.cancel_requested = True
    for task in session.scalars(select(Task).where(Task.job_id == job.id).with_for_update()):
        if task.status in TERMINAL:
            continue
        if task.current_attempt_id:
            attempt = session.get(Attempt, task.current_attempt_id)
            if task.status == "queued":
                attempt.status = "cancelled"
                attempt.finished_at = utcnow()
            else:
                marker = attempt_dir(settings.data_dir, job.id, task.id, attempt.id) / "cancel.requested"
                if not marker.exists():
                    write_private(marker, b"cancel\n")
        if task.status == "queued":
            task.status = "cancelled"
            task.failure_reason = "Cancelled before execution"
    aggregate_state(session, job)


def reconcile(session: Session, settings: Settings) -> int:
    now = utcnow()
    recovered = 0
    # Read candidate IDs without locks; re-check under the standard lock order.
    expired = list(session.scalars(select(Attempt).where(Attempt.status == "running", Attempt.lease_until < now)))
    for candidate in expired:
        attempt, _, _ = locked_context(session, candidate.id, candidate.token)
        if attempt.status == "running" and attempt.lease_until < now:
            fail_attempt(session, settings, attempt.id, attempt.token, "Worker lease expired", infrastructure=True)
            recovered += 1
    running = list(session.scalars(select(Attempt).where(Attempt.status == "running", Attempt.started_at < now - timedelta(seconds=settings.task_timeout_seconds))))
    for candidate in running:
        attempt, _, _ = locked_context(session, candidate.id, candidate.token)
        if attempt.status == "running":
            fail_attempt(session, settings, attempt.id, attempt.token, "Task deadline exceeded", timed_out=True)
            recovered += 1
    # A published message may disappear; requeue delivery, relying on start fence.
    queued = session.scalars(select(Outbox).join(Attempt, Outbox.attempt_id == Attempt.id).where(
        Attempt.status == "queued", Outbox.delivered_at < now - timedelta(seconds=settings.lease_seconds)).with_for_update(skip_locked=True))
    for event in queued:
        event.delivered_at = None
        recovered += 1
    for job in session.scalars(select(Job).where(Job.status.not_in(JOB_TERMINAL)).with_for_update(skip_locked=True)):
        aggregate_state(session, job)
    return recovered
