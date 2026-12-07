"""Synthetic contract tests only: these do not establish predictor readiness."""
import csv
import json
from pathlib import Path

import pytest

from backend.app.schemas import AtomRecord, Residue, Target, TargetResult
from backend.app.normalization.translation import for_tool
from workers.discotope3.adapter import normalize, upstream_command, validate_input


@pytest.fixture
def structural_input():
    residues = tuple(Residue(target_id="target", canonical_pos=position, amino_acid=letter,
        observed=position != 2, segment_id=position - 1, author_chain="Z",
        author_resseq={1: -2, 3: 7}.get(position), insertion_code="A" if position == 3 else "")
        for position, letter in enumerate("ACD", 1))
    atoms = tuple(AtomRecord(canonical_pos=position, atom_name=name, residue_name=resname,
        element="N" if name == "N" else "C", x=float(position * 3), y=float(index), z=0.0,
        occupancy=1.0, bfactor=90.0)
        for position, resname in ((1, "ALA"), (3, "ASP"))
        for index, name in enumerate(("N", "CA", "C")))
    target = Target(target_id="target", original_record_id="original", sequence="ACD", model_id=4,
                    chain_id="Z", coordinate_basis="seqres", residue_map=residues, atom_records=atoms)
    return target, for_tool(target, "PDB")


def output(tmp_path, changes=None, omit=False):
    rows = [dict(pdb="selected_A", res_id="1", residue="A", **{"DiscoTope-3.0_score": "0.7"},
                 calibrated_score="0.90000", epitope="False", alphafold_struc_flag="0"),
            dict(pdb="selected_A", res_id="2", residue="D", **{"DiscoTope-3.0_score": "0.8"},
                 calibrated_score="1.2", epitope="True", alphafold_struc_flag="0")]
    if changes:
        rows[-1].update(changes)
    path = tmp_path / "output.csv"
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows[:1] if omit else rows)
    return path


def test_canonical_identity_missing_mask_and_rounding(tmp_path, structural_input):
    target, tool = structural_input
    result = normalize(output(tmp_path), target, tool, "solved", expected_pdb="selected_A")
    validated = TargetResult.model_validate_json(json.dumps(result))
    assert [call.canonical_pos for call in validated.residue_calls] == [1, 2, 3]
    assert [call.positive for call in validated.residue_calls] == [False, None, True]
    assert validated.residue_calls[1].raw_score is None
    assert not validated.residue_calls[1].evaluated
    assert validated.candidates == ()
    assert tool.translation[1].author_resseq == 7
    assert tool.translation[1].insertion_code == "A"


@pytest.mark.parametrize("changes", [
    {"pdb": "selected_B"}, {"res_id": "1"}, {"res_id": "3"}, {"residue": "E"},
    {"calibrated_score": "nan"}, {"calibrated_score": "inf"},
    {"DiscoTope-3.0_score": "1.5"}, {"epitope": "yes"},
    {"epitope": "False"}, {"alphafold_struc_flag": "1"},
])
def test_reject_untrustworthy_output(tmp_path, structural_input, changes):
    target, tool = structural_input
    with pytest.raises(ValueError):
        normalize(output(tmp_path, changes), target, tool, "solved", expected_pdb="selected_A")


def test_missing_observed_output_is_failure(tmp_path, structural_input):
    target, tool = structural_input
    with pytest.raises(ValueError, match="Missing observed"):
        normalize(output(tmp_path, omit=True), target, tool, "solved", expected_pdb="selected_A")


@pytest.mark.parametrize("origin", [None, "", "predicted", "unknown"])
def test_origin_must_be_declared(structural_input, origin):
    with pytest.raises(ValueError, match="Declare"):
        validate_input(*structural_input, origin)


def test_backbone_required(structural_input):
    target, _ = structural_input
    target = target.model_copy(update={"atom_records": target.atom_records[1:]})
    with pytest.raises(ValueError, match="backbone"):
        validate_input(target, for_tool(target, "PDB"), "solved")


def test_payload_and_translation_cannot_change_identity(structural_input):
    target, tool = structural_input
    with pytest.raises(ValueError, match="coordinates"):
        validate_input(target, tool.model_copy(update={"text": tool.text.replace("ALA", "GLY")}), "solved")
    changed = tool.translation[0].model_copy(update={"canonical_pos": 2})
    with pytest.raises(ValueError, match="identity"):
        validate_input(target, tool.model_copy(update={"translation": (changed, tool.translation[1])}), "solved")


def test_command_is_inspected_single_pdb_entrypoint():
    command = upstream_command(Path("/source"), Path("/input/selected.pdb"), Path("/output"),
                               Path("/models"), "alphafold", python="python")
    assert command[:2] == ["python", str(Path("/source") / "discotope3" / "main.py")]
    assert command[command.index("--struc_type") + 1] == "alphafold"
    assert "--cpu_only" in command
    assert "--list_file" not in command
    assert "--multichain_mode" not in command
