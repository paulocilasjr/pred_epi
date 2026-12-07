"""Rebuild two-column reports from retained normalized evidence, without inference."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.consensus import evidence_document, exact_matches, export_table, shared_coverage
from app.schemas import Target, ToolResult


def replay(document: dict, *, view: str = "exact", format: str = "csv") -> str:
    if view not in {"exact", "coverage"} or format not in {"csv", "tsv", "json"}:
        raise ValueError("Unsupported report view or export format")
    if not isinstance(document, dict) or not isinstance(document.get("targets"), list) or not isinstance(document.get("tool_results"), list):
        raise ValueError("Expected audit JSON containing targets and tool_results arrays")
    targets = [Target.model_validate_json(json.dumps(target, allow_nan=False)) for target in document["targets"]]
    results = [ToolResult.model_validate_json(json.dumps(result, allow_nan=False)) for result in document["tool_results"]]
    snapshot = document.get("registry_snapshot", {})
    families = {tool["id"]: tool["family"] for tool in snapshot.get("tools", [])}
    evidence = evidence_document(results, targets, method_families=families)
    if format == "json":
        return json.dumps({"source": "retained_normalized_evidence", "view": view,
                           "registry_snapshot": snapshot, "evidence": evidence},
                          allow_nan=False, sort_keys=True, indent=2) + "\n"
    candidates = [candidate for result in results if result.status == "succeeded"
                  for target_result in result.target_results for candidate in target_result.candidates]
    groups = exact_matches(candidates, targets) if view == "exact" else shared_coverage(candidates, targets)
    return export_table(groups, targets, delimiter="," if format == "csv" else "\t")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audit_json", type=Path)
    parser.add_argument("--view", choices=["exact", "coverage"], default="exact")
    parser.add_argument("--format", choices=["csv", "tsv", "json"], default="csv")
    args = parser.parse_args()
    try:
        raw = args.audit_json.read_bytes()
        document = json.loads(raw)
        report = replay(document, view=args.view, format=args.format)
    except (OSError, ValueError, TypeError, KeyError) as error:
        print(f"Report replay failed: {type(error).__name__}", file=sys.stderr)
        return 1
    print(f"Source SHA-256: {hashlib.sha256(raw).hexdigest()}; no predictor executed", file=sys.stderr)
    sys.stdout.write(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
