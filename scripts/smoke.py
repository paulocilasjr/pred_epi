"""Run a supplied, license-cleared predictor image twice with network disabled.

No image/weights download, registry promotion or synthetic inference is performed.
Without an installed qualifying runtime this command fails the release gate.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
from pathlib import Path
import re
import subprocess
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]
from scripts.release_audit import check_evidence, contained_file
from workers.common import atomic_json, sha256


def identities(result) -> list:
    return sorted((target.target_id, candidate.method_id, candidate.kind, candidate.canonical_residue_ids)
                  for target in result.target_results for candidate in target.candidates)


def container_command(image: str, name: str, request: Path, attempt: Path, models: Path) -> list[str]:
    return ["docker", "create", "--name", name, "--pull", "never", "--network", "none", "--read-only",
            "--user", "10001:10001", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "--pids-limit", "128", "--memory", "5g", "--memory-swap", "5g", "--cpus", "2",
            "--tmpfs", "/tmp:rw,noexec,nosuid,size=128m", "--env", "PYTHONDONTWRITEBYTECODE=1",
            "--mount", f"type=bind,source={request},target=/input/request.json,readonly",
            "--mount", f"type=bind,source={models},target=/models,readonly",
            "--mount", f"type=bind,source={attempt},target=/attempt",
            "--workdir", "/app", "--entrypoint", "python", image, "-m", "workers.measure"]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--request", type=Path)
    parser.add_argument("--image", help="Local immutable sha256 image ID")
    parser.add_argument("--models", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if not all((args.request, args.image, args.models, args.output)):
        print(json.dumps({"passed": False, "reason": "No qualified local runtime supplied; real offline inference gate NOT passed"}))
        return 1
    try:
        from app.schemas import ToolResult, validate_tool_result
        from workers.runner import load_request
    except ImportError:
        parser.error("Actual smoke validation requires the installed backend environment; use its Python interpreter")
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", args.image):
        parser.error("--image must be a locally installed immutable sha256 image ID")
    request_path = args.request.resolve(strict=True)
    models = args.models.resolve(strict=True)
    request, targets = load_request(request_path)
    if request["image_digest"] != args.image:
        parser.error("request image identity differs from supplied image")
    capacity = json.loads(subprocess.run(["docker", "info", "--format", "{{json .}}"],
                                        capture_output=True, text=True, check=True).stdout)
    if capacity["MemTotal"] < 6 * 1024**3:
        parser.error("At least 6 GiB Docker RAM required for this 5 GiB bounded trial")
    args.output.mkdir(parents=True, exist_ok=False)
    output = args.output.resolve()
    tools = json.loads((ROOT / "registry/tools.yaml").read_text())["tools"]
    tool = next(tool for tool in tools if tool["id"] == request["method_id"])
    runs, results = [], []
    for number in (1, 2):
        attempt = output / f"run-{number}"
        attempt.mkdir(mode=0o777)
        attempt.chmod(0o777)
        name = "pred-epi-smoke-" + uuid.uuid4().hex
        command = container_command(args.image, name, request_path, attempt, models)
        subprocess.run(command, capture_output=True, text=True, check=True, timeout=30)
        try:
            with (output / f"stdout-{number}.log").open("wb") as stdout, (output / f"stderr-{number}.log").open("wb") as stderr:
                execution = subprocess.run(["docker", "start", "--attach", name], stdout=stdout, stderr=stderr, timeout=960)
            inspection = subprocess.run(["docker", "inspect", name], capture_output=True, check=True, timeout=30)
            (output / f"inspect-{number}.json").write_bytes(inspection.stdout)
            if execution.returncode:
                raise RuntimeError(f"Real smoke exited {execution.returncode}; retained logs in {output}")
            result = ToolResult.model_validate_json((attempt / "result.json").read_text())
            validate_tool_result(result, targets, expected_job_id=request["job_id"], expected_method_id=request["method_id"])
            if result.image_digest != args.image or result.model_versions != request["model_versions"]:
                raise RuntimeError("Output provenance does not match the actual runtime request")
            for artifact in result.raw_files:
                artifact_path = contained_file(attempt, artifact.path)
                if sha256(artifact_path) != artifact.sha256 or artifact_path.stat().st_size != artifact.size_bytes:
                    raise RuntimeError("Raw output artifact integrity failure")
            if result.status != "succeeded" or {item.target_id for item in result.target_results} != {item.target_id for item in targets}:
                raise RuntimeError("Smoke did not produce successful results for every target")
            results.append(result)
            measurements = json.loads((attempt / "measurements.json").read_text())
            runs.append({"command": command, "measurements": measurements})
        finally:
            subprocess.run(["docker", "rm", "--force", name], capture_output=True, timeout=30)
    if identities(results[0]) != identities(results[1]):
        raise RuntimeError("Repeated inference produced different candidate identities")
    atomic_json(output / "execution-runs.json", {"runs": runs})
    files = {path.relative_to(output).as_posix(): sha256(path) for path in output.rglob("*") if path.is_file()}
    manifest = {"method_id": request["method_id"], "device": "cpu", "tested_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "license_reference": tool["license_reference"], "threshold_reference": (tool.get("threshold_rule") or {}).get("provenance", "user_selected_parameters"),
        "network_mode": "none", "exit_code": 0, "schema_validated": True, "coordinates_validated": True,
        "repeat_identity_verified": True, "revision": tool["revision"], "image_digest": args.image,
        "model_hashes": request["model_versions"], "config_sha256": sha256(request_path),
        "fixture_sha256": sha256(output / "run-1/input.fasta"), "command": runs[0]["command"],
        "elapsed_seconds": runs[0]["measurements"]["elapsed_seconds"],
        "peak_memory_bytes": max(run["measurements"]["peak_memory_bytes"] for run in runs),
        "files": files, "stdout_ref": "stdout-1.log", "stderr_ref": "stderr-1.log",
        "normalized_ref": "run-1/result.json", "repeat_normalized_ref": "run-2/result.json",
        "container_inspect_ref": "inspect-1.json"}
    errors = check_evidence(manifest, output)
    if errors:
        raise RuntimeError("; ".join(errors))
    atomic_json(output / "smoke.json", manifest)
    print(json.dumps({"passed": True, "evidence": str(output / "smoke.json"), "readiness_modified": False}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
