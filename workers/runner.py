"""Isolated fixed-dispatch worker boundary; blocked tools return explicit failures."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import signal
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.registry import parameters_for
from app.schemas import Target, ToolResult, validate_tool_result
from workers.common import artifacts, atomic_json, sha256, supervise
from workers.bepipred3.adapter import REVISION, normalize

def attempt_root() -> Path:
    """Per-attempt directory. Defaults to a container mount; sandboxed launches set it explicitly."""
    return Path(os.environ.get("PRED_EPI_ATTEMPT_ROOT", "/attempt"))


SAFE_ID = re.compile(r"^[A-Za-z0-9_-]{1,100}$")
REQUEST_KEYS = {"job_id", "attempt_id", "method_id", "targets", "parameter_snapshot",
                "image_digest", "model_versions"}


def load_request(path: Path) -> tuple[dict, list[Target]]:
    if path.stat().st_size > 32 * 1024**2:
        raise ValueError("Worker request exceeds 32 MiB")
    request = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(request, dict) or set(request) != REQUEST_KEYS:
        raise ValueError("Request must contain exactly the documented worker protocol fields")
    for key in ("job_id", "attempt_id", "method_id"):
        if not isinstance(request[key], str) or not SAFE_ID.fullmatch(request[key]):
            raise ValueError(f"Unsafe {key}")
    if not isinstance(request["targets"], list) or not 1 <= len(request["targets"]) <= 100:
        raise ValueError("Request requires 1-100 normalized targets")
    targets = [Target.model_validate_json(json.dumps(target)) for target in request["targets"]]
    if len({target.target_id for target in targets}) != len(targets):
        raise ValueError("Duplicate target IDs")
    if any(target.job_id not in (None, request["job_id"]) for target in targets):
        raise ValueError("Cross-job target")
    return request, targets


def gate(tool: dict, request: dict, runtime: dict, *, qualification: bool) -> None:
    if not qualification and (tool.get("status") != "ready" or tool.get("enabled") is not True):
        detail = "; ".join(item["detail"] for item in tool.get("blockers", []))
        raise RuntimeError(f"{tool['id']} blocked ({tool.get('status')}): {detail}")
    if tool["id"] != "bepipred3":
        raise RuntimeError(f"{tool['id']}: no verified local adapter/runtime installed; see registry blockers")
    if runtime.get("method_id") != tool["id"] or runtime.get("revision") != REVISION:
        raise RuntimeError("Missing pinned BepiPred-3 runtime manifest")
    for component in ("code", "weights", "dependencies"):
        clearance = runtime.get("licenses", {}).get(component, {})
        if clearance.get("approved") is not True or not clearance.get("reference"):
            raise RuntimeError(f"Runtime {component} license approval/reference missing")
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", runtime.get("image_digest", "")):
        raise RuntimeError("Immutable runtime image identity required")
    if request["image_digest"] != runtime["image_digest"] or request["model_versions"] != runtime.get("model_hashes"):
        raise RuntimeError("Request runtime identity does not match installed manifest")
    # Re-validate at this trust boundary: only declared, in-range choices are accepted.
    if parameters_for(tool, request["parameter_snapshot"]) != request["parameter_snapshot"]:
        raise ValueError("Parameter snapshot differs from the registry-validated configuration")
    if not runtime.get("files") or not runtime.get("model_hashes"):
        raise RuntimeError("Runtime source and model checksum lock required")
    required_models = {"/models/esm2_t33_650M_UR50D.pt", "/models/esm2_t33_650M_UR50D-contact-regression.pt"}
    required_models.update(f"/opt/predictor/bp3/BP3Models/BP3C50IDFFNN/Fold{index}.pt" for index in range(1, 6))
    if not required_models <= set(runtime["model_hashes"]):
        raise RuntimeError("All five BP3 folds and both ESM-2 checkpoints must be hash-locked")
    if "/opt/predictor/bp3/bepipred3.py" not in runtime["files"]:
        raise RuntimeError("Pinned upstream implementation hash missing")
    for name, expected in runtime["files"].items():
        path = Path(name)
        if ".." in path.parts or not (str(path).startswith("/opt/predictor/") or str(path).startswith("/models/")):
            raise ValueError("Runtime lock may only reference installed source and models")
        if any(parent.is_symlink() for parent in (path, *path.parents)) or sha256(path) != expected:
            raise ValueError(f"Runtime asset integrity failure: {name}")
    for name, checksum in runtime["model_hashes"].items():
        if runtime["files"].get(name) != checksum:
            raise ValueError("Model identity missing from verified installed files")


def execute(request: dict, targets: list[Target], output: Path, *, registry: Path,
            runtime_path: Path, qualification: bool, timeout: float,
            cancellation: threading.Event) -> dict:
    started = time.monotonic()
    result = {"job_id": request["job_id"], "method_id": request["method_id"], "status": "failed",
              "parameter_snapshot": request["parameter_snapshot"], "elapsed_seconds": 0.0,
              "image_digest": request["image_digest"], "model_versions": request["model_versions"],
              "target_results": [], "raw_files": [], "failure_reason": None}
    try:
        tools = json.loads(registry.read_text(encoding="utf-8"))["tools"]
        tool = next((tool for tool in tools if tool["id"] == request["method_id"]), None)
        if tool is None:
            raise ValueError("Unknown method ID")
        runtime = json.loads(runtime_path.read_text(encoding="utf-8")) if runtime_path.exists() else {}
        gate(tool, request, runtime, qualification=qualification)
        if output.parent.resolve() != attempt_root().resolve():
            raise ValueError("Predictor execution requires the isolated attempt directory")
        if any(target.coordinate_basis != "fasta" for target in targets):
            raise ValueError("BepiPred-3 adapter currently accepts normalized FASTA targets only")
        aliases = {f"target_{index}": target.target_id for index, target in enumerate(targets)}
        (output.parent / "input.fasta").write_text("".join(
            f">target_{index}\n{target.sequence}\n" for index, target in enumerate(targets)), encoding="ascii")
        atomic_json(output.parent / "parameters.json", request["parameter_snapshot"])
        atomic_json(output.parent / "coordinate-map.json", {"targets": request["targets"], "aliases": aliases})
        execution = supervise([sys.executable, "/app/workers/bepipred3/invoke.py"], output.parent,
                              timeout=timeout, cancellation=cancellation,
                              env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1", TORCH_HOME="/models/cache",
                                       PRED_EPI_ATTEMPT_ROOT=str(attempt_root())))
        result["status"] = execution.status
        if execution.status != "succeeded":
            result["failure_reason"] = f"Predictor {execution.status}; exit {execution.returncode}; see stderr.log"
        else:
            result["target_results"] = normalize(output.parent / "raw/raw_output.csv", targets, aliases, "raw/raw_output.csv",
                                                threshold=request["parameter_snapshot"]["threshold"])
    except (OSError, ValueError, RuntimeError) as error:
        result["status"] = "failed"
        result["target_results"] = []
        result["failure_reason"] = str(error)
    result["elapsed_seconds"] = time.monotonic() - started
    result["raw_files"] = artifacts(output.parent)
    validated = ToolResult.model_validate_json(json.dumps(result))
    validate_tool_result(validated, targets, expected_job_id=request["job_id"], expected_method_id=request["method_id"])
    atomic_json(output, validated.model_dump(mode="json"))
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--request", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--timeout", type=float, default=900)
    parser.add_argument("--qualification", action="store_true", help="Trusted offline harness only; licenses and hashes still required")
    args = parser.parse_args()
    if args.output.name != "result.json" or not args.output.parent.is_dir():
        parser.error("output must be result.json inside a pre-created isolated attempt directory")
    if args.output.parent.is_symlink() or any(item.name != "tmp" for item in args.output.parent.iterdir()):
        parser.error("attempt directory must be empty and not a symlink")
    request, targets = load_request(args.request)
    with (args.output.parent / ".claim").open("x") as claim:
        claim.write(request["attempt_id"])
    cancellation = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: cancellation.set())
    signal.signal(signal.SIGINT, lambda *_: cancellation.set())
    result = execute(request, targets, args.output, registry=ROOT / "registry/tools.yaml",
                     runtime_path=Path("/models/runtime.json"), qualification=args.qualification,
                     timeout=args.timeout, cancellation=cancellation)
    return 0 if result["status"] == "succeeded" else 1


if __name__ == "__main__":
    raise SystemExit(main())
