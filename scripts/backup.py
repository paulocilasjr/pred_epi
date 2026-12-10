"""Consistent, binary-safe backup and verified restore of the platform's durable state.

    python scripts/backup.py backup  <new-empty-directory>
    python scripts/backup.py restore <backup-directory>      # into an ISOLATED deployment, never prod

A backup holds a pg_dump custom-format archive, a tar of the jobs volume, the registry and a SHA-256
manifest taken at the same checkpoint. Submission is paused by stopping api/orchestrator/workers first.
Credentials (.env) are deliberately NOT included: back them up separately with equivalent access control.
Output is streamed by Python, never through PowerShell text redirection.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
COMPOSE = ["docker", "compose", "-f", "compose.yaml", "-f", "compose.predictors.yaml", "--profile", "predictors"]
ACTIVE = ["api", "orchestrator"]
VOLUME = "pred-epi_jobs"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def compose(*args, **kwargs):
    return subprocess.run([*COMPOSE, *args], cwd=ROOT, check=True, **kwargs)


def active_services() -> list[str]:
    names = compose("ps", "--services", "--status", "running", capture_output=True, text=True).stdout.split()
    return [name for name in names if name in ACTIVE or name.startswith("worker-")]


def backup(destination: Path) -> None:
    if destination.exists() and any(destination.iterdir()):
        raise SystemExit("Refusing to write into a non-empty directory")
    destination.mkdir(parents=True, exist_ok=True)
    paused = active_services()
    if paused:
        compose("stop", *paused)
    try:
        with (destination / "database.dump").open("xb") as stream:
            compose("exec", "-T", "postgres", "pg_dump", "--format=custom", "-U", "pred_epi", "pred_epi", stdout=stream)
        subprocess.run(["docker", "run", "--rm", "-v", f"{VOLUME}:/data:ro", "-v", f"{destination.resolve()}:/backup",
                        "alpine:3.20", "tar", "czf", "/backup/jobs.tar.gz", "-C", "/data", "."], check=True)
    finally:
        if paused:
            compose("start", *paused)
    (destination / "tools.yaml").write_bytes((ROOT / "registry/tools.yaml").read_bytes())
    files = {name: sha256(destination / name) for name in ("database.dump", "jobs.tar.gz", "tools.yaml")}
    manifest = {"created_at": dt.datetime.now(dt.timezone.utc).isoformat(), "files": files, "volume": VOLUME}
    (destination / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"backup": str(destination), "files": files}, indent=2))


def verify(source: Path) -> dict:
    manifest = json.loads((source / "manifest.json").read_text(encoding="utf-8"))
    for name, expected in manifest["files"].items():
        if sha256(source / name) != expected:
            raise SystemExit(f"Backup integrity failure: {name}")
    return manifest


def restore(source: Path) -> None:
    verify(source)
    paused = active_services()
    if paused:
        compose("stop", *paused)
    with (source / "database.dump").open("rb") as stream:
        compose("exec", "-T", "postgres", "pg_restore", "--clean", "--if-exists", "--no-owner",
                "-U", "pred_epi", "-d", "pred_epi", stdin=stream)
    subprocess.run(["docker", "run", "--rm", "-v", f"{VOLUME}:/data", "-v", f"{source.resolve()}:/backup:ro",
                    "alpine:3.20", "sh", "-c", "find /data -mindepth 1 -delete && tar xzf /backup/jobs.tar.gz -C /data"], check=True)
    registry_matches = (source / "tools.yaml").read_bytes() == (ROOT / "registry/tools.yaml").read_bytes()
    print(json.dumps({"restored": str(source), "registry_matches_checkout": registry_matches,
                      "next": "Verify artifact hashes in the UI/API, then restart: python scripts/deploy.py up"}, indent=2))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["backup", "restore", "verify"])
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    if args.command == "backup":
        backup(args.path)
    elif args.command == "restore":
        restore(args.path)
    else:
        print(json.dumps(verify(args.path), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
