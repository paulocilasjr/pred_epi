"""Resolve pinned upstream requirements inside bounded disposable Linux containers.

This checks installability only. It does not install predictors, execute inference,
clear package licenses, or mark any registry method ready.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
from pathlib import Path
import subprocess
import time

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("method", choices=("discotope3", "bepipred3"))
    parser.add_argument("--ca-bundle", type=Path, help="Explicit trusted enterprise PEM bundle; TLS stays verified")
    parser.add_argument("--cpu-torch", action="store_true", help="Include omitted CPU torch dependency in BP3 resolution")
    parser.add_argument("--contracts-only", action="store_true", help="Resolve only worker-boundary schema dependencies")
    args = parser.parse_args()
    acquisition = json.loads((ROOT / "vendor" / args.method / "acquisition.json").read_text())
    source = ROOT / "vendor" / args.method / acquisition["revision"]
    output = ROOT / "vendor" / args.method / ("contract-resolution" if args.contracts_only else "dependency-resolution")
    output.mkdir(exist_ok=True)
    image = "python:3.11-slim" if args.method == "discotope3" else "python:3.10-slim"
    info = subprocess.run(["docker", "info", "--format", "{{json .}}"], capture_output=True, text=True, check=True)
    capacity = json.loads(info.stdout)
    if capacity["MemTotal"] < 3 * 1024**3:
        raise RuntimeError("At least 3 GiB Docker memory needed for bounded resolution")
    # Binary wheels only: avoid uncontrolled legacy compiler jobs on this host.
    command = ["docker", "run", "--rm", "--memory", "2g", "--memory-swap", "2g", "--cpus", "2",
               "--pids-limit", "128", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
               "--mount", f"type=bind,source={source},target=/source,readonly",
               "--mount", f"type=bind,source={output},target=/evidence",
               image, "python", "-m", "pip", "install", "--dry-run", "--ignore-installed", "--only-binary=:all:",
               "--report", "/evidence/pip-report.json", "-r", "/source/requirements.txt"]
    if args.contracts_only:
        command[-2:] = ["pydantic==2.12.5", "typing-extensions==4.15.0"]
    if args.ca_bundle:
        certificate = args.ca_bundle.resolve(strict=True)
        image_index = command.index(image)
        command[image_index:image_index] = ["--mount", f"type=bind,source={certificate},target=/trust.pem,readonly",
                                          "--env", "PIP_CERT=/trust.pem"]
    if args.method == "discotope3" or args.cpu_torch:
        command.extend(["--extra-index-url", "https://download.pytorch.org/whl/cpu", "torch==2.10.0+cpu"])
    started = time.monotonic()
    with (output / "stdout.log").open("w", encoding="utf-8") as stdout, (output / "stderr.log").open("w", encoding="utf-8") as stderr:
        result = subprocess.run(command, stdout=stdout, stderr=stderr, timeout=600)
    evidence = {"method_id": args.method, "revision": acquisition["revision"], "command": command,
                "exit_code": result.returncode, "elapsed_seconds": time.monotonic() - started,
                "tested_at": dt.datetime.now(dt.timezone.utc).isoformat(),
                "docker_memory_bytes": capacity["MemTotal"], "container_memory_limit_bytes": 2 * 1024**3,
                "inference_verified": False, "license_clearance": "pending transitive package review"}
    (output / "execution.json").write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(evidence, indent=2))
    raise SystemExit(result.returncode)


if __name__ == "__main__":
    main()
