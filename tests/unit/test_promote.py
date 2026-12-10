import copy
import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from app.registry import load_registry, parameters_for  # noqa: E402
from scripts.promote import promote  # noqa: E402

EVIDENCE = {"method_id": "bepipred3", "revision": "a" * 40, "image_digest": "sha256:" + "b" * 64,
            "model_hashes": {"/models/x.pt": "c" * 64}, "tested_at": "2026-12-10T00:00:00+00:00", "device": "cpu"}


def registry():
    return json.loads((ROOT / "registry/tools.yaml").read_text(encoding="utf-8"))


def test_promotion_requires_explicit_license_approval():
    with pytest.raises(ValueError, match="license"):
        promote(registry(), "bepipred3", EVIDENCE, "d" * 64, license_reference="", license_approval="x", now="t")
    with pytest.raises(ValueError, match="different method"):
        promote(registry(), "epidope", EVIDENCE, "d" * 64, license_reference="r", license_approval="x", now="t")


def test_promoted_registry_passes_the_runtime_gate_and_others_stay_disabled(tmp_path):
    data = registry()
    promote(data, "bepipred3", EVIDENCE, "d" * 64, license_reference="ref", license_approval="approved by PI", now="t")
    path = tmp_path / "tools.yaml"
    path.write_text(json.dumps(data))
    loaded = load_registry(path)
    assert [tool["id"] for tool in loaded["tools"] if tool["enabled"]] == ["bepipred3"]


def test_user_selected_policy_tool_can_be_enabled_but_threshold_is_still_required(tmp_path):
    data = registry()
    evidence = dict(EVIDENCE, method_id="scannet")
    promote(data, "scannet", evidence, "d" * 64, license_reference="ref", license_approval="ok", now="t")
    path = tmp_path / "tools.yaml"
    path.write_text(json.dumps(data))
    tool = next(t for t in load_registry(path)["tools"] if t["id"] == "scannet")
    with pytest.raises(ValueError, match="requires you to choose: threshold"):
        parameters_for(tool, {})
    assert parameters_for(tool, {"threshold": 0.3})["threshold"] == 0.3


def test_unready_registry_cannot_enable(tmp_path):
    data = registry()
    data["tools"][0]["enabled"] = True
    path = tmp_path / "tools.yaml"
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        load_registry(path)
