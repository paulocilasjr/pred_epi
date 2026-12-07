"""Offline executable verification of Phase 0 evidence, never predictor readiness."""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
IDS = {
    "bepipred2", "bepipred3", "kolaskar", "epidope", "sema1d", "discotope3",
    "ellipro", "scannet", "sema3d", "graphbepi", "emini", "parker",
    "chou_fasman", "karplus_schulz", "abcpred", "bcepred", "ibce_el",
    "discotope2", "seppa3", "jameson_wolf",
}
REQUIRED = {
    "id", "display_name", "family", "algorithm_version", "upstream_url",
    "revision", "image_digest", "model_hashes", "license_status",
    "license_reference", "input_types", "output_kind", "default_parameters",
    "threshold_rule", "supported_devices", "resource_class", "enabled",
    "status", "last_smoke_test", "limitations",
}


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def validate(registry: dict, pins: dict, audit: dict) -> None:
    require(registry["schema_version"] == 1, "unknown registry schema")
    tools = registry["tools"]
    require(len(tools) == 20 and {tool["id"] for tool in tools} == IDS, "all 20 unique IDs required")
    require(sum(tool["profile"] == "core" for tool in tools) == 10, "ten core methods required")
    statuses = set(registry["policy"]["statuses"])
    require("needs_threshold" in statuses, "threshold blocker status missing")
    require(not registry["policy"]["runtime_downloads_allowed"], "runtime downloads forbidden")
    for tool in tools:
        require(REQUIRED <= tool.keys(), f"missing fields: {tool['id']}")
        require(tool["status"] in statuses, "unknown status")
        require(tool["enabled"] is False and tool["status"] != "ready", "audit must not fabricate readiness")
        smoke = tool["last_smoke_test"]
        if smoke is not None:
            require(tool["status"] == "test_failed" and smoke.get("status") == "failed"
                    and smoke.get("exit_code") != 0 and bool(smoke.get("evidence_directory"))
                    and bool(smoke.get("error")), "failed smoke must retain explicit failure evidence")
        require(tool["model_hashes"] == {} and tool["image_digest"] is None, "unacquired artifact pin")
        require(tool["supported_devices"] == [], "unverified device claim")
        require(tool["blockers"] and tool["evidence_refs"], "missing blocker evidence")
        require(set(tool["license_details"]) == {"code", "weights", "dependencies"}, "component license separation")
        if tool["profile"] == "optional_scale":
            require(tool["category"] == "physicochemical_scale", "scale cannot masquerade as predictor")
        revision = tool["revision"]
        if revision is not None:
            require(bool(re.fullmatch(r"[0-9a-f]{40}", revision)), "unresolved commit")
            matches = [record for record in pins["repositories"].values() if "https://github.com/" + record["repository"] == tool["upstream_url"]]
            require(len(matches) == 1 and matches[0]["revision"] == revision, "registry pin mismatch")
        rule = tool["threshold_rule"]
        if rule is not None:
            require(rule["operator"] in {">", ">="} and isinstance(rule["value"], (float, int)), "invalid threshold")
            require(revision in rule["provenance"], "threshold must cite pinned source")
    by_id = {tool["id"]: tool for tool in tools}
    require(by_id["bepipred2"]["family"] == by_id["bepipred3"]["family"], "BepiPred family mismatch")
    require(by_id["sema1d"]["family"] == by_id["sema3d"]["family"], "SEMA family mismatch")
    require(by_id["jameson_wolf"]["profile"] == "excluded", "commercial method must remain excluded")
    require(by_id["ibce_el"]["input_types"] == ["PEPTIDE"], "peptide classifier is not full-protein inference")
    for name, record in pins["repositories"].items():
        captured = audit["repositories"][name]
        require(record["revision"] == captured["revision"], "captured revision mismatch")
        require(record["revision"] == json.loads(captured["commit_request"]["stdout"])["sha"], "resolved commit mismatch")
        for path, source in record["files"].items():
            evidence = captured["files"][path]
            digest = hashlib.sha256(evidence["text"].encode("utf-8")).hexdigest()
            require(digest == source["sha256"] == evidence["sha256"], f"source checksum mismatch: {name}/{path}")
            require(source["url"] == evidence["url"] and record["revision"] in source["url"], "source URL not pinned")


class AuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry_bytes = (ROOT / "registry/tools.yaml").read_bytes()
        cls.registry = json.loads(cls.registry_bytes)
        cls.pins = json.loads((ROOT / "locks/upstream-pins.json").read_text(encoding="utf-8"))
        cls.audit = json.loads((ROOT / "locks/upstream-audit.json").read_text(encoding="utf-8"))

    def test_actual_registry_and_source_checksums(self) -> None:
        validate(self.registry, self.pins, self.audit)
        canonical = json.dumps(self.registry, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
        self.assertEqual(hashlib.sha256(canonical).hexdigest(), self.pins["registry_canonical_json_sha256"])

    def test_reject_ready_without_inference(self) -> None:
        registry = copy.deepcopy(self.registry)
        registry["tools"][0].update(status="ready", enabled=True)
        with self.assertRaisesRegex(ValueError, "fabricate readiness"):
            validate(registry, self.pins, self.audit)

    def test_reject_missing_method(self) -> None:
        registry = copy.deepcopy(self.registry)
        registry["tools"].pop()
        with self.assertRaisesRegex(ValueError, "20 unique"):
            validate(registry, self.pins, self.audit)

    def test_reject_duplicate_method(self) -> None:
        registry = copy.deepcopy(self.registry)
        registry["tools"][-1] = registry["tools"][0]
        with self.assertRaisesRegex(ValueError, "20 unique"):
            validate(registry, self.pins, self.audit)

    def test_reject_tampered_evidence(self) -> None:
        audit = copy.deepcopy(self.audit)
        audit["repositories"]["bepipred3"]["files"]["README.md"]["text"] += "tampered"
        with self.assertRaisesRegex(ValueError, "checksum mismatch"):
            validate(self.registry, self.pins, audit)

    def test_reject_moving_revision(self) -> None:
        registry = copy.deepcopy(self.registry)
        registry["tools"][1]["revision"] = "main"
        with self.assertRaisesRegex(ValueError, "unresolved commit"):
            validate(registry, self.pins, self.audit)

    def test_pinned_threshold_boundaries(self) -> None:
        by_id = {tool["id"]: tool for tool in self.registry["tools"]}
        checks = [
            ("bepipred3", "bp3/bepipred3.py", "res >= var_threshold", ">=", 0.1512),
            ("discotope3", "discotope3/main.py", "calibrated_scores >= calibrated_score_epi_threshold", ">=", 0.9),
            ("graphbepi", "test.py", "predi>args.threshold", ">", 0.1763),
        ]
        for method, path, expression, operator, value in checks:
            with self.subTest(method=method):
                text = self.audit["repositories"][method]["files"][path]["text"]
                self.assertIn(expression, text)
                self.assertEqual(by_id[method]["threshold_rule"]["operator"], operator)
                self.assertEqual(by_id[method]["threshold_rule"]["value"], value)

    def test_ambiguous_policies_remain_blocked(self) -> None:
        by_id = {tool["id"]: tool for tool in self.registry["tools"]}
        for method in ("sema1d", "sema3d", "scannet", "epidope"):
            self.assertEqual(by_id[method]["status"], "needs_threshold")
            self.assertIsNone(by_id[method]["threshold_rule"])
        source = self.audit["repositories"]["epidope"]["files"]["epidope/epidope2.py"]["text"]
        self.assertIn("score > epitope_threshold", source)
        self.assertIn("score >= epitope_threshold", source)

    def test_all_official_pages_have_recorded_outcome(self) -> None:
        self.assertEqual(len(self.audit["pages"]), 11)
        for page in self.audit["pages"].values():
            result = page["request"]
            self.assertIn("exit_code", result)
            if result["exit_code"] == 0:
                parsed = json.loads(result["stdout"])
                self.assertEqual(parsed["status"], 200)
                self.assertTrue(parsed["final_url"])
            else:
                self.assertTrue(result["stderr"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
