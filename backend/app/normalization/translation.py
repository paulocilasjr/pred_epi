"""Fixed single-chain tool inputs and identity-checked translation tables."""
from __future__ import annotations

from ..schemas import Contract, Target
from . import UploadValidationError


class Translation(Contract):
    tool_pos: int
    target_id: str
    canonical_pos: int
    amino_acid: str
    author_chain: str | None
    author_resseq: int | None
    insertion_code: str
    observed: bool
    segment_id: int


class ToolInput(Contract):
    target_id: str
    kind: str
    text: str
    normalized_chain: str | None
    translation: tuple[Translation, ...]


def for_tool(target: Target, kind: str) -> ToolInput:
    """Produce FASTA or normalized PDB with no user-controlled output paths.

    Structure input contains one original model and selected chain only, with
    selected conformers, chain A and sequential observed-residue numbering.
    Translation is mandatory: these tool indices are never canonical indices.
    """
    if kind not in {"FASTA", "PDB"}:
        raise UploadValidationError("Tool input kind must be FASTA or PDB.")
    residues = target.residue_map if kind == "FASTA" else tuple(residue for residue in target.residue_map if residue.observed)
    if not residues:
        raise UploadValidationError("No observed residues available for a structure predictor.")
    translations = tuple(Translation(tool_pos=index, target_id=target.target_id, canonical_pos=residue.canonical_pos,
                                     amino_acid=residue.amino_acid, author_chain=residue.author_chain,
                                     author_resseq=residue.author_resseq, insertion_code=residue.insertion_code,
                                     observed=residue.observed, segment_id=residue.segment_id)
                         for index, residue in enumerate(residues, 1))
    if kind == "FASTA":
        if target.coordinate_basis == "observed" and len({residue.segment_id for residue in residues}) > 1:
            raise UploadValidationError("Observed-sequence fallback contains unresolved gaps; sequence predictors require validated full sequence or explicit segment inputs.")
        return ToolInput(target_id=target.target_id, kind=kind, text=f">target\n{target.sequence}\n",
                         normalized_chain=None, translation=translations)
    if not target.atom_records:
        raise UploadValidationError("Structural target has no retained atom coordinates.")
    position_map = {item.canonical_pos: item.tool_pos for item in translations}
    lines = []
    previous_position = None
    previous_segment = None
    for serial, atom in enumerate(target.atom_records, 1):
        position = position_map[atom.canonical_pos]
        segment = target.residue_map[atom.canonical_pos - 1].segment_id
        if previous_position is not None and position != previous_position and segment != previous_segment:
            lines.append("TER")
        previous_position, previous_segment = position, segment
        # Fixed width output; original altloc choices remain in canonical metadata.
        name = atom.atom_name if len(atom.atom_name) == 4 else " " + atom.atom_name.ljust(3)
        if serial > 99999 or position > 9999 or any(not -999.999 <= value <= 9999.999 for value in (atom.x, atom.y, atom.z)):
            raise UploadValidationError("Coordinates exceed supported fixed-width normalized PDB range.")
        lines.append(f"ATOM  {serial:5d} {name:4s} {atom.residue_name:3s} A{position:4d}    "
                     f"{atom.x:8.3f}{atom.y:8.3f}{atom.z:8.3f}{atom.occupancy:6.2f}{atom.bfactor:6.2f}          {atom.element:>2s}  ")
    lines.extend(("TER", "END"))
    return ToolInput(target_id=target.target_id, kind=kind, text="\n".join(lines) + "\n",
                     normalized_chain="A", translation=translations)


def backmap(tool_input: ToolInput, tool_pos: int, amino_acid: str) -> Translation:
    if type(tool_pos) is not int or tool_pos < 1 or tool_pos > len(tool_input.translation):
        raise UploadValidationError("Predictor returned an unknown tool-relative position.")
    translation = tool_input.translation[tool_pos - 1]
    if translation.tool_pos != tool_pos or translation.amino_acid != amino_acid:
        raise UploadValidationError("Predictor residue identity does not match normalized input.")
    return translation
