"""Acquire public pinned sources for local, noncommercial predictor preparation.

This is bootstrap tooling, not a predictor worker or proof of readiness.
GitHub archive acquisition is performed through gh; license notices are retained.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]
METHODS = ("discotope3", "bepipred3", "epidope")


def checked_members(archive: zipfile.ZipFile) -> list[zipfile.ZipInfo]:
    members = archive.infolist()
    if sum(member.file_size for member in members) > 512 * 1024 * 1024:
        raise ValueError("Source archive exceeds 512 MiB expanded size")
    for member in members:
        path = PurePosixPath(member.filename)
        if path.is_absolute() or ".." in path.parts or "\\" in member.filename or ":" in member.filename:
            raise ValueError("Unsafe archive path")
        if (member.external_attr >> 16) & 0o170000 == 0o120000:
            raise ValueError("Source archive contains a symlink")
    return members


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def acquire(method: str, gh: str, vendor: Path) -> dict:
    pins = json.loads((ROOT / "locks/upstream-pins.json").read_text())
    source = pins["repositories"][method]
    revision = source["revision"]
    destination = vendor / method / revision
    if destination.exists():
        raise FileExistsError(f"Refusing to overwrite existing acquisition: {destination}")
    command = [gh, "api", "-H", "Authorization: anonymous", f"repos/{source['repository']}/zipball/{revision}"]
    result = subprocess.run(command, env=dict(os.environ, GH_TOKEN="anonymous-public-api"), capture_output=True, timeout=240)
    if result.returncode:
        raise RuntimeError(result.stderr.decode("utf-8", errors="replace"))
    with zipfile.ZipFile(io.BytesIO(result.stdout)) as archive:
        members = checked_members(archive)
        roots = {PurePosixPath(member.filename).parts[0] for member in members}
        if len(roots) != 1:
            raise ValueError("Expected one archive root")
        for member in members:
            relative = PurePosixPath(member.filename).parts[1:]
            if not relative or member.is_dir():
                continue
            output = destination.joinpath(*relative)
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(archive.read(member))
    files = {path.relative_to(destination).as_posix(): digest(path) for path in destination.rglob("*") if path.is_file()}
    for name, evidence in source["files"].items():
        if files.get(name) != evidence["sha256"]:
            raise ValueError(f"Pinned source digest mismatch: {name}")
    pointers = {}
    for path in destination.rglob("*"):
        if path.is_file() and path.stat().st_size < 1024:
            text = path.read_bytes()
            if text.startswith(b"version https://git-lfs.github.com/spec/v1"):
                pointers[path.relative_to(destination).as_posix()] = text.decode("ascii")
    record = {"method_id": method, "revision": revision, "repository": source["repository"],
              "archive_sha256": hashlib.sha256(result.stdout).hexdigest(), "files": files,
              "unresolved_lfs_pointers": pointers, "inference_verified": False,
              "acquisition_command": command}
    manifest = vendor / method / "acquisition.json"
    manifest.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return record


def verify(method: str, vendor: Path) -> dict:
    record = json.loads((vendor / method / "acquisition.json").read_text())
    destination = vendor / method / record["revision"]
    for name, expected in record["files"].items():
        if digest(destination / name) != expected:
            raise ValueError(f"Acquired asset changed: {name}")
    return record


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("method", choices=METHODS)
    parser.add_argument("--gh")
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--noncommercial-acquisition", action="store_true")
    args = parser.parse_args()
    vendor = ROOT / "vendor"
    if not args.verify and not (args.gh and args.noncommercial_acquisition):
        parser.error("Acquisition requires --gh and --noncommercial-acquisition; this is not a redistribution license clearance")
    if not args.verify:
        vendor.mkdir(exist_ok=True)
        ignore = vendor / ".gitignore"
        if not ignore.exists():
            ignore.write_text("*\n", encoding="ascii")
    record = verify(args.method, vendor) if args.verify else acquire(args.method, args.gh, vendor)
    print(json.dumps({key: value for key, value in record.items() if key != "files"}, indent=2))
    print(f"Verified {len(record['files'])} source/asset hashes; predictor readiness unchanged.")


if __name__ == "__main__":
    main()
