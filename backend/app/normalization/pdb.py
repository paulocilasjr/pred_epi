"""PDB parsing with author identities, conservative gap boundaries and explicit maps."""
from __future__ import annotations

from io import StringIO
import math
import warnings
from uuid import uuid4

from Bio.PDB import PDBParser
from Bio.PDB.PDBExceptions import PDBConstructionException, PDBConstructionWarning
from Bio.Data.PDBData import protein_letters_3to1

from ..schemas import AtomRecord, Residue, Target
from . import MAX_RESIDUES, MAX_TARGETS, UploadValidationError


# Modified residues are intentionally not silently converted to canonical letters.
THREE_TO_ONE = dict(protein_letters_3to1)


def unique_subsequence_positions(observed: str, full: str) -> list[int] | None:
    """Accept only a unique exact order-preserving mapping; no alignment guessing."""
    earliest: list[int] = []
    cursor = 0
    for letter in observed:
        found = full.find(letter, cursor)
        if found == -1:
            return None
        earliest.append(found)
        cursor = found + 1
    latest: list[int] = []
    cursor = len(full)
    for letter in reversed(observed):
        found = full.rfind(letter, 0, cursor)
        if found == -1:
            return None
        latest.append(found)
        cursor = found
    latest.reverse()
    return earliest if earliest == latest else None


def read_seqres(lines: list[str]) -> dict[str, str]:
    entries: dict[str, list[str]] = {}
    counts: dict[str, int] = {}
    serials: dict[str, int] = {}
    for line in lines:
        if line[:6] != "SEQRES":
            continue
        try:
            chain = line[11]
            serial = int(line[7:10])
            count = int(line[13:17])
        except (IndexError, ValueError) as exc:
            raise UploadValidationError("Malformed SEQRES serial, chain or residue count.") from exc
        if serial != serials.get(chain, 0) + 1 or count != counts.get(chain, count):
            raise UploadValidationError("SEQRES lines must have consecutive serials and consistent lengths.")
        serials[chain] = serial
        counts[chain] = count
        entries.setdefault(chain, []).extend(line[19:70].split())
    result = {}
    for chain, residues in entries.items():
        if counts[chain] != len(residues) or len(residues) > MAX_RESIDUES:
            raise UploadValidationError("SEQRES residue count is inconsistent or exceeds 2000 residues.")
        if any(residue not in THREE_TO_ONE for residue in residues):
            raise UploadValidationError("SEQRES contains noncanonical/modified residues; no automatic mapping is enabled.")
        result[chain] = "".join(THREE_TO_ONE[residue] for residue in residues)
    return result


def scan_identity_records(lines: list[str]) -> set[tuple[int, str, int, str]]:
    """Detect lossy parser cases before handing coordinates to Biopython."""
    seen_atoms: set[tuple] = set()
    seen_models: set[int] = set()
    model = 1
    explicit_models = False
    inside_model = False
    last_residue: tuple[int, str, int, str] | None = None
    ter_after: set[tuple[int, str, int, str]] = set()
    seen_coordinates = False
    for line in lines:
        record = line[:6].strip()
        if record == "MODEL":
            if inside_model or (seen_coordinates and not explicit_models):
                raise UploadValidationError("Ambiguous nested MODEL or mixed implicit/explicit model records.")
            try:
                model = int(line[10:14])
            except ValueError as exc:
                raise UploadValidationError("PDB MODEL needs a valid integer serial.") from exc
            if model in seen_models:
                raise UploadValidationError("Duplicate PDB MODEL serial is ambiguous.")
            seen_models.add(model)
            explicit_models = inside_model = True
            last_residue = None
        elif record == "ENDMDL":
            if not inside_model:
                raise UploadValidationError("ENDMDL without MODEL.")
            inside_model = False
        elif record == "TER" and last_residue is not None:
            ter_after.add(last_residue)
        elif record in {"ATOM", "HETATM"}:
            if explicit_models and not inside_model:
                raise UploadValidationError("Coordinates outside explicit MODEL block.")
            if len(line) < 66:
                raise UploadValidationError("PDB coordinate record is truncated; fixed-width coordinates are required.")
            try:
                number = int(line[22:26])
                numeric = [float(line[start:end]) for start, end in ((30, 38), (38, 46), (46, 54), (54, 60), (60, 66))]
            except ValueError as exc:
                raise UploadValidationError("PDB has invalid coordinates, occupancy or B-factor.") from exc
            if not all(math.isfinite(value) for value in numeric) or not 0 <= numeric[3] <= 1:
                raise UploadValidationError("PDB coordinates must be finite and occupancy between 0 and 1.")
            key = (model, line[21], number, line[26], line[12:16].strip(), line[16])
            if key in seen_atoms:
                raise UploadValidationError("Duplicate atom identity/alternate location would lose coordinates.")
            seen_atoms.add(key)
            last_residue = (model, line[21], number, line[26].strip())
            seen_coordinates = True
    if inside_model:
        raise UploadValidationError("MODEL block is missing ENDMDL.")
    return ter_after


def selected_atoms(residue) -> tuple[list, str]:
    if residue.is_disordered() == 2:
        raise UploadValidationError("Alternate residue identities are ambiguous; select a single residue identity before upload.")
    alternatives = residue.get_unpacked_list()
    occupancies: dict[str, float] = {}
    for atom in alternatives:
        label = atom.get_altloc().strip()
        if label:
            occupancies[label] = occupancies.get(label, 0.0) + float(atom.get_occupancy())
    chosen = min(occupancies, key=lambda label: (-occupancies[label], label != "A", label)) if occupancies else ""
    by_name: dict[str, list] = {}
    for atom in alternatives:
        by_name.setdefault(atom.get_name(), []).append(atom)
    atoms = []
    for name, variants in by_name.items():
        eligible = [atom for atom in variants if atom.get_altloc().strip() == chosen]
        if not eligible:
            eligible = [atom for atom in variants if not atom.get_altloc().strip()]
        if len(eligible) != 1:
            raise UploadValidationError("Alternate atom conformers do not form one complete consistent residue.")
        atoms.append(eligible[0])
    return atoms, chosen


def author_adjacent(previous, current) -> bool:
    previous_number, previous_code = previous.id[1], previous.id[2].strip()
    number, code = current.id[1], current.id[2].strip()
    if number == previous_number:
        return (not previous_code and code == "A") or (bool(previous_code) and bool(code) and ord(code) == ord(previous_code) + 1)
    return number == previous_number + 1 and not code


def parse_pdb(text: str) -> tuple[tuple[Target, ...], tuple[str, ...]]:
    lines = text.splitlines()
    seqres = read_seqres(lines)
    ter_after = scan_identity_records(lines)
    try:
        with warnings.catch_warnings(record=True) as parser_warnings:
            warnings.simplefilter("always", PDBConstructionWarning)
            structure = PDBParser(PERMISSIVE=False, QUIET=False).get_structure("upload", StringIO(text))
    except (PDBConstructionException, ValueError, IndexError) as exc:
        raise UploadValidationError(f"PDB cannot be parsed without losing identity: {exc}") from exc
    # Discontinuous chain warnings are represented by segments below, not ignored.
    upload_warnings = tuple(sorted({str(warning.message) for warning in parser_warnings}))
    targets = []
    for model in structure:
        model_serial = model.serial_num if any(line[:6].strip() == "MODEL" for line in lines) else 1
        for chain in model:
            observed = []
            for residue in chain:
                if residue.id[0] == "W":
                    continue
                name = residue.get_resname().strip()
                if name not in THREE_TO_ONE:
                    if residue.id[0] == " ":
                        raise UploadValidationError("PDB polymer contains a noncanonical residue; modified residues are not silently converted.")
                    if any(atom.get_name() in {"CA", "N", "C"} for atom in residue.get_unpacked_list()):
                        raise UploadValidationError("PDB contains an unsupported modified polymer residue.")
                    continue
                atoms, altloc = selected_atoms(residue)
                if not any(atom.get_name() == "CA" for atom in atoms):
                    raise UploadValidationError("Every supported observed polymer residue requires an alpha-carbon atom.")
                observed.append((residue, atoms, altloc))
            if not observed:
                continue
            if len(targets) >= MAX_TARGETS or len(observed) > MAX_RESIDUES:
                raise UploadValidationError("PDB exceeds 20 model/chain targets or 2000 residues per target.")
            observed_sequence = "".join(THREE_TO_ONE[residue.get_resname().strip()] for residue, _, _ in observed)
            target_warnings = []
            full_sequence = seqres.get(chain.id)
            mapping = unique_subsequence_positions(observed_sequence, full_sequence) if full_sequence else None
            if mapping is None:
                sequence = observed_sequence
                mapping = list(range(len(sequence)))
                basis = "observed"
                target_warnings.append("Observed-sequence fallback: SEQRES missing, inconsistent or ambiguously mapped; unresolved gaps remain segment boundaries.")
            else:
                sequence = full_sequence
                basis = "seqres"
            positions = {position: index for index, position in enumerate(mapping)}
            target_id = str(uuid4())
            residue_map = []
            atom_records = []
            segment = 0
            previous_observed = None
            previous_position = None
            previous_state = None
            for position, letter in enumerate(sequence):
                is_observed = position in positions
                if previous_state is not None and previous_state != is_observed:
                    segment += 1
                previous_state = is_observed
                if not is_observed:
                    residue_map.append(Residue(target_id=target_id, canonical_pos=position + 1, amino_acid=letter,
                                               author_chain=chain.id, observed=False, segment_id=segment))
                    continue
                residue, atoms, altloc = observed[positions[position]]
                if previous_observed is not None and previous_position == position - 1:
                    prev_residue, prev_atoms, _ = previous_observed
                    prev_ca = next(atom for atom in prev_atoms if atom.get_name() == "CA")
                    ca = next(atom for atom in atoms if atom.get_name() == "CA")
                    distance = float(prev_ca - ca)
                    identity = (model_serial, chain.id, prev_residue.id[1], prev_residue.id[2].strip())
                    if not author_adjacent(prev_residue, residue) or identity in ter_after or not 0 < distance <= 4.5:
                        segment += 1
                residue_map.append(Residue(target_id=target_id, canonical_pos=position + 1, amino_acid=letter,
                                           author_chain=chain.id, author_resseq=residue.id[1], insertion_code=residue.id[2].strip(),
                                           observed=True, segment_id=segment, altloc=altloc))
                if altloc:
                    target_warnings.append(f"Residue {residue.id[1]}{residue.id[2].strip()}: selected altloc {altloc} by summed occupancy, ties prefer A then lexical label.")
                for atom in atoms:
                    x, y, z = map(float, atom.coord)
                    atom_records.append(AtomRecord(canonical_pos=position + 1, atom_name=atom.get_name(),
                                                   residue_name=residue.get_resname().strip(), element=(atom.element or "").strip(),
                                                   x=x, y=y, z=z, occupancy=float(atom.get_occupancy()),
                                                   bfactor=float(atom.get_bfactor()), original_altloc=atom.get_altloc().strip()))
                previous_observed = (residue, atoms, altloc)
                previous_position = position
            targets.append(Target(target_id=target_id, original_record_id=f"model:{model_serial}/chain:{chain.id}",
                                  model_id=model_serial, chain_id=chain.id, sequence=sequence, coordinate_basis=basis,
                                  residue_map=tuple(residue_map), atom_records=tuple(atom_records), warnings=tuple(target_warnings)))
    if not targets:
        raise UploadValidationError("PDB contains no supported protein chains.")
    return tuple(targets), upload_warnings
