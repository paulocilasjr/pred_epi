"""Trusted Celery control plane; native inference stays blocked without a sandbox.

The broker supplies only an attempt ID and its fence token, never executable
arguments. ``launcher`` injection is for trusted infrastructure tests, not a
configuration option or a predictor replacement.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import logging
import os
from pathlib import Path
import signal
import stat
import subprocess
import sys
import time
from typing import Callable

from ..config import Settings
from ..db.session import session_factory
from ..schemas import ToolResult
from . import sandbox
from .artifacts import inside, write_private
from .dispatcher import celery_app as make_celery_app
from .service import fail_attempt, finish_attempt, heartbeat, mark_process_stopped, start_attempt

logger = logging.getLogger(__name__)
RUNTIME_BLOCKER = (
    "Native inference disabled: this method is not enabled and ready in the registry. "
    "Enabling requires verified smoke evidence; a shared read-write jobs mount or "
    "Docker socket is never a substitute for the per-attempt sandbox."
)
OUTPUT_CHECK_SECONDS = 1.0
MAX_RESULT_BYTES = 32 * 1024 * 1024


class RuntimeUnavailable(RuntimeError):
    pass


@dataclass(frozen=True)
class TrustedLaunch:
    """Trusted executable specification, never deserialized from broker/job data."""

    argv: tuple[str, ...]


def runner_request(manifest: dict) -> dict:
    return {
        "job_id": manifest["job_id"], "attempt_id": manifest["attempt_id"],
        "method_id": manifest["method_id"], "targets": [manifest["target"]],
        "parameter_snapshot": manifest["parameters"],
        "image_digest": manifest["tool"]["image_digest"],
        "model_versions": manifest["tool"].get("model_hashes", {}),
    }


def fixed_runner_arguments(manifest: dict, request: str = "/input/request.json",
                          output: str = "/attempt/result.json") -> tuple[str, ...]:
    """Fixed command for the sandboxed runtime; job data never contributes an argument."""
    if manifest["method_id"] != "bepipred3":
        raise RuntimeUnavailable("No verified local launcher for assigned method")
    return (sys.executable if request != "/input/request.json" else "/usr/local/bin/python",
            "/app/workers/runner.py", "--request", request, "--output", output,
            "--timeout", str(manifest["timeout_seconds"]))


def directory_bytes(root: Path) -> int:
    total = 0
    for current, _, names in os.walk(root, followlinks=False):
        for name in names:
            try:
                total += os.lstat(os.path.join(current, name)).st_size
            except OSError:
                pass
    return total


def sandboxed_launcher(manifest: dict, request: Path, output: Path) -> TrustedLaunch:
    """Production launcher: only enabled+ready tools, only inside the confinement layers."""
    tool = manifest["tool"]
    if tool.get("enabled") is not True or tool.get("status") != "ready":
        raise RuntimeUnavailable(RUNTIME_BLOCKER)
    usable, reason = sandbox.available()
    if not usable:
        raise RuntimeUnavailable(f"Native inference disabled: per-attempt sandbox unavailable on this host ({reason})")
    runner = fixed_runner_arguments(manifest, str(request.resolve()), str((output / "result.json").resolve()))
    return TrustedLaunch(argv=(sys.executable, "-m", "app.jobs.sandbox_exec",
                               "--attempt-root", str(output.resolve()), "--request", str(request.resolve()),
                               "--max-file-bytes", str(manifest.get("max_output_bytes", 0)), "--", *runner))


def disabled_native_launcher(manifest: dict, request: Path, output: Path) -> TrustedLaunch:
    # Retained for tests that must prove nothing launches: no environment switch enables it.
    raise RuntimeUnavailable(RUNTIME_BLOCKER)


def terminate_process_group(process: subprocess.Popen) -> None:
    """Reap the trusted child and kill remaining members even after parent exit."""
    for signum, delay in ((signal.SIGTERM, 0.1), (signal.SIGKILL, 0)):
        try:
            os.killpg(process.pid, signum)
        except ProcessLookupError:
            break
        if delay:
            time.sleep(delay)
    process.wait(timeout=10)


def read_result(output: Path, settings: Settings) -> str:
    path = inside(output, "result.json")
    if not stat.S_ISREG(path.stat().st_mode) or path.stat().st_size > MAX_RESULT_BYTES:
        raise ValueError("Missing, nonregular or oversized worker result")
    result = ToolResult.model_validate_json(path.read_bytes())
    if sum(artifact.size_bytes for artifact in result.raw_files) > settings.max_stored_bytes:
        raise ValueError("Worker artifacts exceed configured storage quota")
    # Preserve the native output and its relative references unchanged on disk;
    # the committed contract references its contained subdirectory instead.
    result = result.model_copy(update={
        "raw_files": tuple(artifact.model_copy(update={"path": "output/" + artifact.path})
                           for artifact in result.raw_files),
        "target_results": tuple(part.model_copy(update={
            "candidates": tuple(candidate.model_copy(update={
                "raw_prediction_ref": "output/" + candidate.raw_prediction_ref,
            }) for candidate in part.candidates),
        }) for part in result.target_results),
    })
    return result.model_dump_json()


def execute_attempt(attempt_id: str, lease_token: str, *, settings: Settings,
                    sessions, launcher: Callable = sandboxed_launcher,
                    poll_seconds: float = 0.05) -> str:
    """Run one attempt, then record stop proof only when no descendant process remains."""
    subreaper = False
    preexisting: frozenset[int] = frozenset()
    if sys.platform.startswith("linux"):
        try:
            sandbox.become_subreaper()
            preexisting = frozenset(sandbox.descendants())
            subreaper = True
        except sandbox.SandboxUnavailable:
            logger.warning("Cannot become subreaper; started attempts will be retained without stop proof")
    status = _execute_attempt(attempt_id, lease_token, settings=settings, sessions=sessions,
                              launcher=launcher, poll_seconds=poll_seconds)
    if status != "ignored" and subreaper and sandbox.reap_descendants(exclude=preexisting):
        try:
            with sessions.begin() as session:
                mark_process_stopped(session, attempt_id)
        except Exception as exc:  # stop proof is best-effort; absence only retains data longer
            logger.warning("Could not record process stop proof: %s", type(exc).__name__)
    return status


def _execute_attempt(attempt_id: str, lease_token: str, *, settings: Settings,
                     sessions, launcher: Callable, poll_seconds: float) -> str:
    """Bridge transactional leases and a trusted local subprocess, fail closed."""
    with sessions.begin() as session:
        manifest = start_attempt(session, settings, attempt_id, lease_token)
    if manifest is None:
        return "ignored"
    directory = Path(manifest["attempt_dir"])
    marker = directory / "cancel.requested"
    process = None

    def fail(reason: str, *, infrastructure=False, timed_out=False):
        try:
            with sessions.begin() as session:
                fail_attempt(session, settings, attempt_id, lease_token, reason,
                             infrastructure=infrastructure, timed_out=timed_out)
        except ValueError:
            # A reconciler may already have fenced/replaced this attempt.
            return "abandoned"
        return "timed_out" if timed_out else "failed"

    def live():
        with sessions.begin() as session:
            return heartbeat(session, settings, attempt_id, lease_token)

    try:
        if marker.exists():
            return fail("Cancellation requested")
        output = directory / "output"
        output.mkdir(mode=0o700)
        request = directory / "worker-request.json"
        write_private(request, json.dumps(runner_request(manifest), allow_nan=False).encode())
        launch = launcher({**manifest, "max_output_bytes": settings.max_stored_bytes}, request, output)
        if os.name != "posix":
            raise RuntimeUnavailable("Trusted process supervision requires Linux/POSIX; native inference remains disabled")
        if not isinstance(launch, TrustedLaunch) or not launch.argv:
            raise ValueError("Launcher must supply trusted executable arguments")
        if not live():
            return "abandoned"
        # Do not expose database URLs, bearer tokens or broker credentials to children.
        environment = {"PATH": os.defpath, "PYTHONDONTWRITEBYTECODE": "1",
                       "PYTHONUNBUFFERED": "1", "HF_HUB_OFFLINE": "1",
                       "TRANSFORMERS_OFFLINE": "1", "HF_HUB_DISABLE_TELEMETRY": "1"}
        started = time.monotonic()
        next_heartbeat = started + min(5.0, settings.lease_seconds / 3)
        next_output_check = started + OUTPUT_CHECK_SECONDS
        with (directory / "bridge.stdout.log").open("xb") as stdout, (directory / "bridge.stderr.log").open("xb") as stderr:
            process = subprocess.Popen(launch.argv, cwd=output, env=environment,
                                       stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr,
                                       shell=False, start_new_session=True)
            while process.poll() is None:
                if marker.exists():
                    terminate_process_group(process)
                    return fail("Cancellation requested")
                now = time.monotonic()
                if now - started >= manifest["timeout_seconds"]:
                    terminate_process_group(process)
                    return fail("Task deadline exceeded", timed_out=True)
                if now >= next_output_check:
                    next_output_check = now + OUTPUT_CHECK_SECONDS
                    if directory_bytes(output) > settings.max_stored_bytes:
                        terminate_process_group(process)
                        return fail("Predictor output exceeded the configured storage quota")
                if now >= next_heartbeat:
                    if not live():
                        return "abandoned"
                    next_heartbeat = now + min(5.0, settings.lease_seconds / 3)
                time.sleep(poll_seconds)
            terminate_process_group(process)
        if marker.exists():
            return fail("Cancellation requested")
        if time.monotonic() - started >= manifest["timeout_seconds"]:
            return fail("Task deadline exceeded", timed_out=True)
        if not live():
            return "abandoned"
        if not (output / "result.json").exists():
            return fail("Worker exited without a result", infrastructure=True)
        result_json = read_result(output, settings)
        if process.returncode != 0 and json.loads(result_json)["status"] == "succeeded":
            return fail("Worker reported success after a nonzero process exit")
        with sessions.begin() as session:
            accepted = finish_attempt(session, settings, attempt_id, lease_token, result_json)
        return "committed" if accepted else "ignored"
    except RuntimeUnavailable as exc:
        return fail(str(exc))
    except ValueError:
        return fail("Worker output or lease validation failed")
    except Exception as exc:
        # Logs contain exception types, never tokens, sequences or connection URLs.
        logger.warning("Worker control-plane failure: %s", type(exc).__name__)
        if process is not None:
            terminate_process_group(process)
            process = None
        return fail("Worker control-plane infrastructure failure", infrastructure=True)
    finally:
        if process is not None:
            terminate_process_group(process)


celery_app = make_celery_app(os.environ.get("PRED_EPI_REDIS_URL", "redis://redis:6379/0"))
celery_app.conf.update(task_reject_on_worker_lost=True)


@celery_app.task(name="pred_epi.execute", ignore_result=True, acks_late=True)
def execute(attempt_id: str, lease_token: str) -> str:
    settings = Settings.from_env()
    return execute_attempt(attempt_id, lease_token, settings=settings,
                           sessions=session_factory(settings.database_url))
