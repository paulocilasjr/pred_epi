"""Check immutable offline smoke evidence; never run a predictor or promote readiness."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path, PurePosixPath
import re
import subprocess
from typing import Any


SHA256 = re.compile(r"^[0-9a-f]{64}$")
REVISION = re.compile(r"^[0-9a-f]{40}([0-9a-f]{24})?$")


def immutable_revision(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    return bool(REVISION.fullmatch(value) or (
        value.startswith("archive-sha256:") and SHA256.fullmatch(value[15:])
    ))


def load_json(text: str) -> Any:
    def unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"duplicate JSON key: {key}")
            result[key] = value
        return result

    def reject_constant(value: str) -> None:
        raise ValueError(f"nonfinite JSON constant: {value}")

    return json.loads(text, object_pairs_hook=unique_object, parse_constant=reject_constant)


def contained_file(root: Path, reference: str) -> Path:
    """Evidence references are relative POSIX paths without symlinks or traversal."""
    if not isinstance(reference, str) or not reference or "\\" in reference:
        raise ValueError("invalid evidence path")
    relative = PurePosixPath(reference)
    if relative.is_absolute() or any(part in ("..", ".") for part in reference.split("/")):
        raise ValueError("evidence path escapes its root")
    if ":" in reference or any(not part for part in reference.split("/")):
        raise ValueError("invalid evidence path")
    current = root.resolve()
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError("symlink evidence is not accepted")
    current.resolve().relative_to(root.resolve())
    if not current.is_file():
        raise ValueError("evidence file does not exist")
    return current


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def check_evidence(evidence: Any, root: Path) -> list[str]:
    """Validate checksummed evidence and required offline smoke metadata.

    Hash integrity is necessary but not sufficient: this function cannot prove that
    an operator actually disabled networking or acquired assets lawfully.
    """
    errors: list[str] = []
    if not isinstance(evidence, dict):
        return ["evidence must be a JSON object"]
    for field in ("method_id", "device", "license_reference", "threshold_reference", "tested_at"):
        if not isinstance(evidence.get(field), str) or not evidence[field].strip():
            errors.append(f"{field}: required nonempty string")
    if evidence.get("network_mode") != "none":
        errors.append("network_mode: smoke container must use none")
    if evidence.get("exit_code") != 0 or type(evidence.get("exit_code")) is not int:
        errors.append("exit_code: must be integer zero")
    for field in ("schema_validated", "coordinates_validated", "repeat_identity_verified"):
        if evidence.get(field) is not True:
            errors.append(f"{field}: must be true")
    if not immutable_revision(evidence.get("revision")):
        errors.append("revision: full source commit or archive-sha256 checksum required")
    digest = evidence.get("image_digest")
    if not isinstance(digest, str) or not digest.startswith("sha256:") or not SHA256.fullmatch(digest[7:]):
        errors.append("image_digest: sha256 digest required")
    for field in ("config_sha256", "fixture_sha256"):
        if not isinstance(evidence.get(field), str) or not SHA256.fullmatch(evidence[field]):
            errors.append(f"{field}: SHA-256 required")
    command = evidence.get("command")
    if not isinstance(command, list) or not command or any(not isinstance(arg, str) or not arg for arg in command):
        errors.append("command: nonempty argument array required")
    for field in ("elapsed_seconds", "peak_memory_bytes"):
        value = evidence.get(field)
        if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
            errors.append(f"{field}: finite nonnegative measurement required")
    models = evidence.get("model_hashes")
    if not isinstance(models, dict) or any(not isinstance(value, str) or not SHA256.fullmatch(value) for value in models.values()):
        errors.append("model_hashes: name to SHA-256 map required (empty for weightless tools)")
    files = evidence.get("files")
    if not isinstance(files, dict) or not files:
        errors.append("files: nonempty relative path to SHA-256 map required")
    else:
        for reference, expected in files.items():
            try:
                path = contained_file(root, reference)
                if not isinstance(expected, str) or not SHA256.fullmatch(expected):
                    errors.append(f"files[{reference!r}]: invalid checksum")
                elif file_sha256(path) != expected:
                    errors.append(f"files[{reference!r}]: checksum mismatch")
            except (ValueError, OSError) as error:
                errors.append(f"files[{reference!r}]: {error}")
        for field in ("stdout_ref", "stderr_ref", "normalized_ref", "repeat_normalized_ref", "container_inspect_ref"):
            if not isinstance(evidence.get(field), str) or evidence[field] not in files:
                errors.append(f"{field}: must reference a checksummed evidence file")
        inspect_ref = evidence.get("container_inspect_ref")
        if isinstance(inspect_ref, str) and inspect_ref in files:
            try:
                inspected = load_json(contained_file(root, inspect_ref).read_text(encoding="utf-8"))
                if not isinstance(inspected, list) or len(inspected) != 1 or not isinstance(inspected[0], dict):
                    raise ValueError("expected inspect output for exactly one container")
                container = inspected[0]
                if container.get("HostConfig", {}).get("NetworkMode") != "none":
                    errors.append("container_inspect_ref: actual NetworkMode must be none")
                state = container.get("State", {})
                if (state.get("Status") != "exited" or state.get("ExitCode") != 0
                        or type(state.get("ExitCode")) is not int or state.get("OOMKilled") is not False):
                    errors.append("container_inspect_ref: container must exit successfully without OOM")
            except (ValueError, OSError, AttributeError) as error:
                errors.append(f"container_inspect_ref: {error}")
    return errors


def tracked_asset_errors(root: Path) -> list[str]:
    result = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-z"],
        capture_output=True, check=True,
    )
    errors = []
    for name in result.stdout.decode("utf-8").split("\0"):
        if not name:
            continue
        path = PurePosixPath(name)
        if path.parts[0] in {"vendor", "job-data", "model-cache"}:
            errors.append(f"private runtime asset tracked: {name}")
        if path.name == ".env" or path.suffix.lower() in {".pth", ".pt", ".ckpt", ".safetensors"}:
            errors.append(f"secret or model asset tracked: {name}")
    return errors


def check_registry(registry: Any, evidence_by_method: dict[str, dict]) -> list[str]:
    errors: list[str] = []
    tools = registry.get("tools") if isinstance(registry, dict) else None
    if not isinstance(tools, list):
        return ["registry requires a tools array"]
    seen: set[str] = set()
    for tool in tools:
        if not isinstance(tool, dict) or not isinstance(tool.get("id"), str):
            errors.append("registry contains invalid tool row")
            continue
        identifier = tool["id"]
        if identifier in seen:
            errors.append(f"{identifier}: duplicate registry method ID")
        seen.add(identifier)
        if tool.get("enabled") is True and tool.get("status") != "ready":
            errors.append(f"{identifier}: enabled method is not ready")
        if tool.get("status") != "ready":
            continue
        evidence = evidence_by_method.get(identifier)
        if evidence is None:
            errors.append(f"{identifier}: ready without validated smoke evidence")
            continue
        for field in ("revision", "image_digest", "model_hashes"):
            if tool.get(field) != evidence.get(field):
                errors.append(f"{identifier}: {field} differs from smoke evidence")
        user_selected = tool.get("threshold_policy") == "user_selected" and bool(tool.get("parameter_definitions"))
        if not (tool.get("threshold_rule") or user_selected) or not tool.get("license_reference"):
            errors.append(f"{identifier}: missing threshold or license provenance")
        if not tool.get("last_smoke_test"):
            errors.append(f"{identifier}: missing last_smoke_test")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", type=Path, action="append", default=[])
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--registry", type=Path, help="Registry in JSON-compatible YAML syntax")
    args = parser.parse_args()
    errors = tracked_asset_errors(args.repo)
    evidence_by_method: dict[str, dict] = {}
    for manifest in args.evidence:
        try:
            evidence = load_json(manifest.read_text(encoding="utf-8"))
            manifest_errors = check_evidence(evidence, manifest.parent)
            errors.extend(f"{manifest.name}: {error}" for error in manifest_errors)
            if not manifest_errors:
                identifier = evidence["method_id"]
                if identifier in evidence_by_method:
                    errors.append(f"{identifier}: duplicate smoke manifest")
                evidence_by_method[identifier] = evidence
        except (OSError, ValueError) as error:
            errors.append(f"{manifest.name}: {error}")
    if args.registry:
        try:
            registry = load_json(args.registry.read_text(encoding="utf-8"))
            errors.extend(check_registry(registry, evidence_by_method))
        except (OSError, ValueError) as error:
            errors.append(f"registry: {error}")
    if not args.evidence:
        errors.append("No real offline smoke evidence supplied; predictor release gate NOT passed")
    print(json.dumps({"passed": not errors, "errors": errors}, indent=2))
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
