from __future__ import annotations

import hashlib
from io import StringIO

from Bio.PDB import PDBParser
import pytest

from app.normalization import MAX_UPLOAD_BYTES, UploadValidationError, parse_upload
from app.normalization.pdb import unique_subsequence_positions
from app.normalization.translation import backmap, for_tool


def atom(serial=1, name="CA", residue="ALA", chain="A", number=1, insertion="", altloc="", occupancy=1.0, x=0.0, record="ATOM"):
    return (f"{record:<6}{serial:5d}  {name:<3}{altloc:1s}{residue:>3} {chain:1s}{number:4d}{insertion:1s}   "
            f"{x:8.3f}{0.0:8.3f}{0.0:8.3f}{occupancy:6.2f}{20.0:6.2f}           C  ")


def pdb(*lines):
    return ("\n".join(lines) + "\nEND   \n").encode()


def seqres(names, chain="A"):
    return f"SEQRES   1 {chain} {len(names):4d}  " + " ".join(names)


def test_multi_fasta_unique_ids_and_original_preserved():
    original = b">sample a\r\nACD\r\n>sample b\r\nacd\r\n"
    upload = parse_upload(original, "sample.fa")
    assert len(upload.targets) == 2
    assert upload.original_bytes == original
    assert upload.sha256 == hashlib.sha256(original).hexdigest()
    assert "original_bytes" not in upload.model_dump()
    assert upload.targets[0].original_record_id == "sample a"
    assert upload.targets[0].target_id != upload.targets[1].target_id
    assert upload.targets[0].sequence == upload.targets[1].sequence == "ACD"
    assert all(not residue.observed for residue in upload.targets[0].residue_map)


@pytest.mark.parametrize("data,filename,match", [
    (b"", "x.fa", "nonempty"),
    (b">x\nACD\n>x\nEFG\n", "x.fa", "duplicate header"),
    (b">x\nACX\n", "x.fa", "canonical"),
    (b">x\nAC D\n", "x.fa", "canonical"),
    (b">x\nAC-\n", "x.fa", "canonical"),
    (b">x\nAC*\n", "x.fa", "canonical"),
    (b">x\n", "x.fa", "empty sequence"),
    (b">\nACD\n", "x.fa", "header"),
    (b"ACD\n", "x.fa", "recognizable"),
    (b">x\nACD\n", "x.pdb", "extension"),
    (b">x\nACD\n", "x.exe", "extensions"),
    (b"\xff\xfe", "x.fa", "UTF-8"),
    (b">x\nAC\x00D", "x.fa", "binary"),
])
def test_invalid_uploads(data, filename, match):
    with pytest.raises(UploadValidationError, match=match):
        parse_upload(data, filename)


def test_operational_limits():
    with pytest.raises(UploadValidationError, match="10 MiB"):
        parse_upload(b"A" * (MAX_UPLOAD_BYTES + 1), "x.fa")
    with pytest.raises(UploadValidationError, match="2000"):
        parse_upload(b">x\n" + b"A" * 2001, "x.fa")
    with pytest.raises(UploadValidationError, match="20 FASTA"):
        parse_upload("".join(f">{index}\nAC\n" for index in range(21)).encode(), "x.fa")


def test_author_numbers_insertion_codes_and_gaps():
    data = pdb(atom(number=-1), atom(serial=2, residue="CYS", number=0, x=3.8),
               atom(serial=3, residue="ASP", number=0, insertion="A", x=7.6),
               atom(serial=4, residue="GLU", number=3, x=11.4))
    target = parse_upload(data, "x.pdb").targets[0]
    assert target.sequence == "ACDE"
    assert target.coordinate_basis == "observed"
    assert [(r.author_resseq, r.insertion_code) for r in target.residue_map] == [(-1, ""), (0, ""), (0, "A"), (3, "")]
    assert [r.segment_id for r in target.residue_map] == [0, 0, 0, 1]


def test_multiple_chains_models_preserve_identity():
    data = pdb("MODEL        7", atom(chain="A"), atom(serial=2, chain="B", residue="CYS"), "ENDMDL",
               "MODEL       10", atom(chain="A", residue="ASP"), "ENDMDL")
    targets = parse_upload(data, "x.pdb").targets
    assert [(t.model_id, t.chain_id, t.sequence) for t in targets] == [(7, "A", "A"), (7, "B", "C"), (10, "A", "D")]
    assert len({t.target_id for t in targets}) == 3


def test_blank_chain_preserved():
    target = parse_upload(pdb(atom(chain=" ")), "x.pdb").targets[0]
    assert target.chain_id == " "
    assert target.residue_map[0].author_chain == " "


def test_altloc_highest_occupancy_then_A():
    data = pdb(atom(altloc="B", occupancy=0.4, x=9.0), atom(serial=2, altloc="A", occupancy=0.6, x=1.0))
    target = parse_upload(data, "x.pdb").targets[0]
    assert target.residue_map[0].altloc == "A"
    assert target.atom_records[0].x == 1.0
    tied = parse_upload(pdb(atom(altloc="B", occupancy=0.5), atom(serial=2, altloc="A", occupancy=0.5)), "x.pdb").targets[0]
    assert tied.residue_map[0].altloc == "A"


def test_seqres_unique_mapping_preserves_unobserved_residues():
    data = pdb(seqres(["ALA", "CYS", "ASP", "GLU"]), atom(number=10), atom(serial=2, residue="ASP", number=12, x=7.6),
               atom(serial=3, residue="GLU", number=13, x=11.4))
    target = parse_upload(data, "x.pdb").targets[0]
    assert target.coordinate_basis == "seqres"
    assert target.sequence == "ACDE"
    missing = target.residue_map[1]
    assert not missing.observed and missing.author_resseq is None
    assert [r.segment_id for r in target.residue_map] == [0, 1, 2, 2]


def test_ambiguous_seqres_fallback_and_unique_mapping_algorithm():
    assert unique_subsequence_positions("AA", "AAA") is None
    assert unique_subsequence_positions("AD", "ACD") == [0, 2]
    assert unique_subsequence_positions("AD", "AC") is None
    target = parse_upload(pdb(seqres(["ALA", "ALA"]), atom()), "x.pdb").targets[0]
    assert target.coordinate_basis == "observed" and target.sequence == "A"
    assert "fallback" in target.warnings[0]


def test_ter_and_coordinate_gaps_split_segments():
    target = parse_upload(pdb(atom(), "TER", atom(serial=2, residue="CYS", number=2, x=3.8),
                             atom(serial=3, residue="ASP", number=3, x=30)), "x.pdb").targets[0]
    assert [r.segment_id for r in target.residue_map] == [0, 1, 2]


@pytest.mark.parametrize("lines,match", [
    ([atom(), atom()], "Duplicate atom"),
    ([atom(residue="MSE", record="HETATM")], "modified"),
    ([atom(residue="UNK")], "noncanonical"),
    ([atom(name="N")], "alpha-carbon"),
    (["MODEL        1", atom()], "ENDMDL"),
    (["MODEL        1", atom(), "ENDMDL", "MODEL        1", atom(), "ENDMDL"], "Duplicate PDB MODEL"),
    ([atom(occupancy=-0.2)], "occupancy"),
    ([atom(x=float("nan"))], "finite"),
    (["ATOM      1"], "truncated"),
])
def test_malformed_pdb(lines, match):
    with pytest.raises(UploadValidationError, match=match):
        parse_upload(pdb(*lines), "x.pdb")


def test_structure_input_is_single_chain_and_backmaps():
    upload = parse_upload(pdb(seqres(["ALA", "CYS", "ASP"], chain="B"), atom(chain="B", number=-2),
                              atom(serial=2, chain="B", residue="ASP", number=5, x=7.6),
                              atom(serial=3, chain="C", residue="GLU")), "x.pdb")
    tool = for_tool(upload.targets[0], "PDB")
    structure = PDBParser(QUIET=True).get_structure("normalized", StringIO(tool.text))
    assert [chain.id for chain in structure[0]] == ["A"]
    assert [r.id[1] for r in structure[0]["A"]] == [1, 2]
    mapped = backmap(tool, 2, "D")
    assert (mapped.canonical_pos, mapped.author_chain, mapped.author_resseq) == (3, "B", 5)
    with pytest.raises(UploadValidationError, match="identity"):
        backmap(tool, 2, "C")
    with pytest.raises(UploadValidationError, match="unknown"):
        backmap(tool, 0, "A")


def test_gap_fallback_is_not_silently_concatenated_for_sequence_predictor():
    target = parse_upload(pdb(atom(number=1), atom(serial=2, residue="CYS", number=9, x=3.8)), "x.pdb").targets[0]
    with pytest.raises(UploadValidationError, match="unresolved gaps"):
        for_tool(target, "FASTA")
    structure_input = for_tool(target, "PDB")
    assert structure_input.text.splitlines().count("TER") == 2
    assert structure_input.translation[0].segment_id != structure_input.translation[1].segment_id


def test_fasta_translation_does_not_use_original_header_as_path():
    target = parse_upload(b">../../unsafe <script>\nACD\n", "x.fa").targets[0]
    tool = for_tool(target, "FASTA")
    assert tool.text == ">target\nACD\n"
    assert backmap(tool, 1, "A").canonical_pos == 1
    with pytest.raises(UploadValidationError, match="observed"):
        for_tool(target, "PDB")
