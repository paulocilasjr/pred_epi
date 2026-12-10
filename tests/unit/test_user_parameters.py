"""Open scientific decisions are user-selected, validated parameters."""
import json
from pathlib import Path

import pytest

from app.registry import parameters_for

ROOT = Path(__file__).resolve().parents[2]
TOOLS = {t["id"]: t for t in json.loads((ROOT / "registry/tools.yaml").read_text(encoding="utf-8"))["tools"]}


@pytest.mark.parametrize("method", ["sema1d", "sema3d", "scannet", "bepipred2", "kolaskar", "parker", "chou_fasman", "karplus_schulz"])
def test_methods_without_a_published_rule_require_a_user_choice(method):
    with pytest.raises(ValueError, match="requires you to choose"):
        parameters_for(TOOLS[method], {})
    assert parameters_for(TOOLS[method], {"threshold": 0.25})["threshold"] == 0.25


def test_threshold_is_range_and_type_checked():
    with pytest.raises(ValueError, match="out of range"):
        parameters_for(TOOLS["scannet"], {"threshold": 1.5})
    with pytest.raises(ValueError, match="wrong type"):
        parameters_for(TOOLS["scannet"], {"threshold": "0.3"})
    with pytest.raises(ValueError, match="declared"):
        parameters_for(TOOLS["scannet"], {"command": "rm -rf /"})


def test_source_defaults_remain_but_can_be_overridden_per_experiment():
    assert parameters_for(TOOLS["bepipred3"], {})["threshold"] == 0.1512
    assert parameters_for(TOOLS["bepipred3"], {"threshold": 0.3})["threshold"] == 0.3
    assert parameters_for(TOOLS["epidope"], {"residue_operator": ">="})["residue_operator"] == ">="
    with pytest.raises(ValueError, match="not an allowed value"):
        parameters_for(TOOLS["epidope"], {"residue_operator": "<"})
    with pytest.raises(ValueError, match="not an allowed value"):
        parameters_for(TOOLS["bepipred3"], {"smooth": True})


def test_every_default_is_a_declared_parameter_or_fixed_mode():
    for tool in TOOLS.values():
        if tool.get("parameter_definitions"):
            for name in tool["default_parameters"]:
                assert name in tool["parameter_definitions"] or tool["id"] == "scannet", (tool["id"], name)
