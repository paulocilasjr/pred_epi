"""Artifact containment and immutable writes under trusted generated identifiers."""
import hashlib
import os
from pathlib import Path, PurePosixPath
from uuid import UUID


def identifier(value: str) -> str:
    if str(UUID(value)) != value:
        raise ValueError("Invalid internal identifier")
    return value


def inside(root: Path, relative: str) -> Path:
    if "\\" in relative or ":" in relative or "\x00" in relative:
        raise ValueError("Invalid artifact path")
    path = PurePosixPath(relative)
    if path.is_absolute() or any(part in {"", ".", ".."} for part in relative.split("/")):
        raise ValueError("Artifact traversal is forbidden")
    root = root.resolve()
    destination = root.joinpath(*path.parts)
    if root not in destination.resolve().parents:
        raise ValueError("Artifact escapes authorized directory")
    for parent in (destination, *destination.parents):
        if parent == root:
            break
        if parent.is_symlink():
            raise ValueError("Artifact symlinks are forbidden")
    return destination


def upload_path(data_dir: Path, upload_id: str) -> Path:
    return data_dir / "uploads" / identifier(upload_id) / "original"


def attempt_dir(data_dir: Path, job_id: str, task_id: str, attempt_id: str) -> Path:
    return data_dir / "jobs" / identifier(job_id) / identifier(task_id) / identifier(attempt_id)


def write_private(path: Path, content: bytes, *, same_content_ok: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if same_content_ok and path.exists():
        if path.is_symlink() or not path.is_file() or path.read_bytes() != content:
            raise ValueError("Existing immutable input differs from assigned bytes")
        return
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "wb") as handle:
        handle.write(content)
        handle.flush()
        os.fsync(handle.fileno())


def verify_artifact(directory: Path, manifest) -> Path:
    path = inside(directory, manifest.path)
    if not path.is_file() or path.stat().st_size != manifest.size_bytes:
        raise ValueError("Artifact missing or size mismatch")
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    if digest.hexdigest() != manifest.sha256:
        raise ValueError("Artifact checksum mismatch")
    return path
