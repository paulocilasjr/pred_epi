"""Synthetic evidence integrity tests, not real prediction smoke tests."""

import importlib.util
import json
from pathlib import Path
import tempfile
import unittest


SPEC = importlib.util.spec_from_file_location(
    "release_audit", Path(__file__).resolve().parents[2] / "scripts" / "release_audit.py"
)
audit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audit)


class EvidenceIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.output = self.root / "synthetic.json"
        self.output.write_text("{}", encoding="utf-8")
        self.inspect = self.root / "inspect.json"
        self.inspect.write_text(json.dumps([{
            "HostConfig": {"NetworkMode": "none"},
            "State": {"Status": "exited", "ExitCode": 0, "OOMKilled": False},
        }]), encoding="utf-8")
        self.evidence = {
            "method_id": "synthetic-test-only",
            "device": "cpu",
            "license_reference": "synthetic fixture",
            "threshold_reference": "synthetic fixture",
            "tested_at": "2026-12-07T00:00:00Z",
            "network_mode": "none",
            "exit_code": 0,
            "schema_validated": True,
            "coordinates_validated": True,
            "repeat_identity_verified": True,
            "revision": "a" * 40,
            "image_digest": "sha256:" + "b" * 64,
            "config_sha256": "c" * 64,
            "fixture_sha256": "d" * 64,
            "command": ["synthetic-fixture"],
            "elapsed_seconds": 0.1,
            "peak_memory_bytes": 1024,
            "model_hashes": {},
            "files": {"synthetic.json": audit.file_sha256(self.output)},
        }
        for field in ("stdout_ref", "stderr_ref", "normalized_ref", "repeat_normalized_ref", "container_inspect_ref"):
            self.evidence[field] = "synthetic.json"
        self.evidence["container_inspect_ref"] = "inspect.json"
        self.evidence["files"]["inspect.json"] = audit.file_sha256(self.inspect)

    def test_synthetic_shape_validates(self):
        self.assertEqual(audit.check_evidence(self.evidence, self.root), [])

    def test_no_evidence_is_not_a_pass(self):
        self.assertTrue(audit.check_evidence({}, self.root))

    def test_corrupted_output_fails(self):
        self.output.write_text("modified", encoding="utf-8")
        self.assertTrue(any("checksum mismatch" in error for error in audit.check_evidence(self.evidence, self.root)))

    def test_network_access_is_not_offline(self):
        self.evidence["network_mode"] = "bridge"
        self.assertTrue(any("network_mode" in error for error in audit.check_evidence(self.evidence, self.root)))

    def test_nonfinite_resource_measurement_fails(self):
        self.evidence["elapsed_seconds"] = float("nan")
        self.assertTrue(any("elapsed_seconds" in error for error in audit.check_evidence(self.evidence, self.root)))

    def test_boolean_exit_code_fails(self):
        self.evidence["exit_code"] = False
        self.assertTrue(any("exit_code" in error for error in audit.check_evidence(self.evidence, self.root)))

    def test_archive_revision_does_not_need_invented_commit(self):
        self.evidence["revision"] = "archive-sha256:" + "f" * 64
        self.assertEqual(audit.check_evidence(self.evidence, self.root), [])

    def test_json_duplicate_claims_are_rejected(self):
        with self.assertRaises(ValueError):
            audit.load_json('{"network_mode":"bridge","network_mode":"none"}')

    def test_json_nonfinite_constants_are_rejected(self):
        for constant in ("NaN", "Infinity", "-Infinity"):
            with self.subTest(constant=constant), self.assertRaises(ValueError):
                audit.load_json('{"value":' + constant + '}')

    def test_actual_container_network_must_match_claim(self):
        data = json.loads(self.inspect.read_text(encoding="utf-8"))
        data[0]["HostConfig"]["NetworkMode"] = "bridge"
        self.inspect.write_text(json.dumps(data), encoding="utf-8")
        self.evidence["files"]["inspect.json"] = audit.file_sha256(self.inspect)
        self.assertTrue(any("actual NetworkMode" in error for error in audit.check_evidence(self.evidence, self.root)))

    def test_path_traversal_fails(self):
        for reference in ("../synthetic.json", "/absolute.json", "C:/secret", "nested/../../secret", "nested\\secret", "./synthetic.json"):
            with self.subTest(reference=reference), self.assertRaises(ValueError):
                audit.contained_file(self.root, reference)

    def test_unchecksummed_output_reference_fails(self):
        self.evidence["normalized_ref"] = "missing.json"
        self.assertTrue(any("normalized_ref" in error for error in audit.check_evidence(self.evidence, self.root)))

    def test_ready_registry_needs_matching_evidence(self):
        registry = {"tools": [{"id": "A", "status": "ready", "enabled": True}]}
        self.assertTrue(any("without validated" in error for error in audit.check_registry(registry, {})))

    def test_disabled_registry_is_not_readiness_claim(self):
        registry = {"tools": [{"id": "A", "status": "needs_artifact", "enabled": False}]}
        self.assertEqual(audit.check_registry(registry, {}), [])

    def test_enabled_blocked_method_fails(self):
        registry = {"tools": [{"id": "A", "status": "needs_license", "enabled": True}]}
        self.assertTrue(audit.check_registry(registry, {}))

    def test_mismatched_revision_fails(self):
        tool = dict(self.evidence, id="A", status="ready", enabled=True,
                    threshold_rule="synthetic", last_smoke_test="synthetic")
        tool["revision"] = "e" * 40
        self.assertTrue(any("revision differs" in error for error in audit.check_registry(
            {"tools": [tool]}, {"A": self.evidence}
        )))


if __name__ == "__main__":
    unittest.main()
