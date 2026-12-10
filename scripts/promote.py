"""Promote ONE method to ready/enabled from passing smoke evidence plus an explicit license approval.

This is the only supported way to change readiness. It never runs a predictor and never accepts a
license: you supply the approval statement and reference, which are recorded verbatim in the registry.
The registry canonical-hash pin in locks/upstream-pins.json is updated so the audit stays consistent.

    python scripts/promote.py --method bepipred3 --evidence <dir>/smoke.json \
        --license-reference <url-or-record> --approve-license "<who approved, on what basis>"
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend"))
from app.registry import load_registry  # noqa: E402
from scripts.release_audit import check_evidence, check_registry, load_json  # noqa: E402


def canonical_sha256(registry: dict) -> str:
    return hashlib.sha256(json.dumps(registry, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=True).encode("utf-8")).hexdigest()


def promote(registry: dict, method: str, evidence: dict, evidence_sha256: str, *,
            license_reference: str, license_approval: str, now: str) -> dict:
    tool = next((item for item in registry["tools"] if item["id"] == method), None)
    if tool is None:
        raise ValueError(f"Unknown method {method}")
    if evidence.get("method_id") != method:
        raise ValueError("Evidence belongs to a different method")
    if not license_reference.strip() or not license_approval.strip():
        raise ValueError("A license reference and an explicit approval statement are required")
    tool.update({
        "revision": evidence["revision"], "image_digest": evidence["image_digest"],
        "model_hashes": evidence["model_hashes"], "license_status": "approved",
        "license_reference": license_reference,
        "status": "ready", "enabled": True, "blockers": [],
        "last_smoke_test": {"tested_at": evidence["tested_at"], "device": evidence["device"],
                            "evidence_sha256": evidence_sha256, "promoted_at": now,
                            "peak_memory_bytes": evidence.get("peak_memory_bytes"),
                            "elapsed_seconds": evidence.get("elapsed_seconds")},
    })
    tool.setdefault("license_details", {})["approval"] = {"statement": license_approval, "recorded_at": now}
    return tool


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--method", required=True)
    parser.add_argument("--evidence", required=True, type=Path, help="smoke.json from scripts/smoke.py")
    parser.add_argument("--license-reference", required=True)
    parser.add_argument("--approve-license", required=True,
                        help="Your explicit approval statement (recorded verbatim; not inferred)")
    parser.add_argument("--registry", type=Path, default=ROOT / "registry/tools.yaml")
    parser.add_argument("--pins", type=Path, default=ROOT / "locks/upstream-pins.json")
    args = parser.parse_args()

    evidence = load_json(args.evidence.read_text(encoding="utf-8"))
    errors = check_evidence(evidence, args.evidence.parent)
    if errors:
        print(json.dumps({"promoted": False, "errors": errors}, indent=2))
        return 1
    registry = json.loads(args.registry.read_text(encoding="utf-8"))
    promote(registry, args.method, evidence, hashlib.sha256(args.evidence.read_bytes()).hexdigest(),
            license_reference=args.license_reference, license_approval=args.approve_license,
            now=dt.datetime.now(dt.timezone.utc).isoformat())
    errors = check_registry(registry, {args.method: evidence})
    if errors:
        print(json.dumps({"promoted": False, "errors": errors}, indent=2))
        return 1
    candidate = args.registry.with_suffix(".candidate")
    candidate.write_text(json.dumps(registry, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    try:
        load_registry(candidate)           # enforces the same gate the application applies at runtime
    except ValueError as error:
        candidate.unlink()
        print(json.dumps({"promoted": False, "errors": [str(error)]}, indent=2))
        return 1
    candidate.replace(args.registry)
    pins = json.loads(args.pins.read_text(encoding="utf-8"))
    pins["registry_canonical_json_sha256"] = canonical_sha256(registry)
    args.pins.write_text(json.dumps(pins, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"promoted": True, "method": args.method,
                      "next": "Restart api/orchestrator, then: python scripts/deploy.py build && python scripts/deploy.py up"}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
