"""Shared process supervision and atomic, attempt-local evidence publication."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import threading
import time


@dataclass(frozen=True)
class Execution:
    status: str
    returncode: int
    elapsed_seconds: float


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_json(path: Path, value: dict) -> None:
    if path.is_symlink() or path.exists():
        raise FileExistsError(f"Refusing to replace published artifact: {path}")
    temporary = path.with_name(path.name + ".partial")
    with temporary.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, indent=2, allow_nan=False)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def terminate_group(process: subprocess.Popen, grace: float = 1.0) -> None:
    if os.name == "nt":
        # /T kills descendants as well; never interpolate a request into a shell.
        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                       capture_output=True, timeout=15)
    else:
        try:
            os.killpg(process.pid, signal.SIGTERM)
            time.sleep(grace)
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=10)


def supervise(command: list[str], output: Path, *, timeout: float,
              cancellation: threading.Event, cwd: Path | None = None,
              env: dict[str, str] | None = None) -> Execution:
    """Execute trusted argv only; callers own method-specific fixed dispatch."""
    if timeout <= 0 or not command or any(not isinstance(arg, str) for arg in command):
        raise ValueError("Invalid command or timeout")
    started = time.monotonic()
    kwargs = ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt"
              else {"start_new_session": True})
    with (output / "stdout.log").open("xb") as stdout, (output / "stderr.log").open("xb") as stderr:
        process = subprocess.Popen(command, stdout=stdout, stderr=stderr, cwd=cwd, env=env, **kwargs)
        status = "failed"
        try:
            while process.poll() is None:
                if cancellation.is_set():
                    status = "cancelled"
                    terminate_group(process)
                    break
                if time.monotonic() - started >= timeout:
                    status = "timed_out"
                    terminate_group(process)
                    break
                time.sleep(0.05)
            else:
                status = "succeeded" if process.returncode == 0 else "failed"
        finally:
            # A successful parent must not leave asynchronous descendants alive.
            if os.name != "nt" or process.poll() is None:
                terminate_group(process, grace=0.05)
    return Execution(status, process.returncode, time.monotonic() - started)


def artifacts(root: Path) -> list[dict]:
    result = []
    for path in sorted(root.rglob("*")):
        if path.relative_to(root).parts[0] == "tmp":
            continue  # sandbox scratch space is untrusted and never published as evidence
        if path.is_symlink():
            raise ValueError("Symlink output is forbidden")
        if path.is_file() and path.name not in {"result.json", "result.json.partial", ".claim"}:
            path.resolve().relative_to(root.resolve())
            result.append({"path": path.relative_to(root).as_posix(), "sha256": sha256(path),
                           "size_bytes": path.stat().st_size})
    return result
