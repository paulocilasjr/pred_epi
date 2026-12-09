"""Read a user-specified final result table while preserving its reported calls."""
from __future__ import annotations

import csv
import io
import math
import re


MAX_ROWS = 10_000
MAX_BYTES = 10 * 1024 * 1024
MAX_SET_SIZE = 2_000
MAX_TOTAL_MEMBERS = 20_000
FIELDS = (
    "target", "start", "end", "chain", "model", "coordinate_basis", "sequence",
    "score", "called", "kind", "start_insertion", "end_insertion", "residue_set",
)
CALLS = {"true": True, "yes": True, "1": True, "false": False, "no": False, "0": False}
SET_COLUMNS = {
    "residues", "residuelist", "residueset", "residueids", "canonicalresidueids",
    "positions", "residuepositions", "clusterresidues", "clustermembers", "discontinuousresidues",
}
IDENTITY_COLUMNS = {
    **{key.replace("_", ""): key for key in (
        "target", "start", "end", "chain", "model", "coordinate_basis", "kind",
        "start_insertion", "end_insertion", "called", "score",
    )},
    "chainid": "chain", "authorchain": "chain", "modelid": "model", "modelnumber": "model",
    "insertioncode": "start_insertion", "icode": "start_insertion", "candidatetype": "kind",
    "candidatekind": "kind",
    "from": "start", "startpos": "start", "startposition": "start", "startresidue": "start",
    "to": "end", "stop": "end", "endpos": "end", "endposition": "end", "endresidue": "end",
    "startinsertioncode": "start_insertion", "endinsertioncode": "end_insertion",
    "protein": "target", "proteinid": "target", "targetid": "target", "accession": "target",
    "sequenceid": "target", "pdbid": "target",
    "call": "called", "iscandidate": "called", "iscalled": "called", "positive": "called",
    "ispositive": "called", "isepitope": "called", "binarycall": "called", "scorebool": "called",
    "predictedclass": "called", "binaryprediction": "called", "label": "called",
    "rawscore": "score", "predictionscore": "score", "epitopescore": "score",
    "calibratedscore": "score", "probability": "score",
}


def _columns(header: list[str], mapping: dict[str, str], target_id: str | None) -> dict[str, int]:
    if not 1 <= len(header) <= 128 or any(not name or len(name) > 256 or not name.isprintable() for name in header):
        raise ValueError("Expected 1 to 128 named CSV or TSV columns.")
    exact = {name: index for index, name in enumerate(header)}
    folded = {name.casefold(): index for index, name in enumerate(header)}
    if len(folded) != len(header):
        raise ValueError("Column names must be unique regardless of capitalization.")
    indexes = {}
    for field in FIELDS:
        index = exact.get(mapping[field]) if field in mapping else folded.get(field)
        if index is not None:
            indexes[field] = index
        elif field in mapping or (field == "target" and target_id is None):
            raise ValueError(f"Missing column for {field}. Check the file header and column mapping.")
    if "start" not in indexes and "residue_set" not in indexes:
        raise ValueError("Map a start column or a residue_set column.")
    if len(set(indexes.values())) != len(indexes):
        raise ValueError("A source column may only be mapped to one field.")
    for index, name in enumerate(header):
        key = re.sub(r"[\W_]", "", name.casefold())
        if key in {"negative", "isnegative", "notcalled", "isnonepitope"}:
            raise ValueError("A negative-oriented call column requires an explicit conversion to positive call semantics.")
        if key in SET_COLUMNS and index not in (indexes.get("residue_set"), indexes.get("sequence")):
            raise ValueError("A residue-set table requires a format that preserves every member of the set.")
        identity = IDENTITY_COLUMNS.get(key)
        if identity and indexes.get(identity) != index:
            raise ValueError(f"Map the source column {name!r} to {identity} to preserve its identity.")
    return indexes


def _position(value: str) -> int:
    if not re.fullmatch(r"[+-]?[0-9]{1,10}", value) or abs(int(value)) > 1_000_000_000:
        raise ValueError("Expected an integer residue position between -1000000000 and 1000000000.")
    return int(value)


def _score(value: str) -> float | None:
    if not value:
        return None
    if not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", value):
        raise ValueError("Expected a finite numeric score.")
    parsed = float(value)
    if not math.isfinite(parsed):
        raise ValueError("Expected a finite numeric score.")
    return parsed


def _members(value: str) -> list[tuple[int, str]]:
    tokens = re.split(r"[,;|]", value)
    if len(tokens) > MAX_SET_SIZE:
        raise ValueError(f"A residue set may contain at most {MAX_SET_SIZE} explicit members.")
    members = []
    for token in tokens:
        match = re.fullmatch(r"([+-]?[0-9]{1,10})(?:\^([A-Za-z0-9]))?", token.strip())
        if not match:
            raise ValueError("List individual positions separated by ;, | or comma, with optional ^insertion codes.")
        members.append((_position(match[1]), match[2] or ""))
    if len(members) != len(set(members)):
        raise ValueError("A residue set contains a duplicate member.")
    return members


def _bounds(row, members):
    if members:
        first, last = min(members), max(members)
        for field, (pos, code) in (("start", first), ("end", last)):
            if row.get(field) and _position(row[field]) != pos:
                raise ValueError(f"The supplied {field} conflicts with the explicit residue set.")
            insertion = field + "_insertion"
            if insertion in row and (row.get(field) or row[insertion]) and row[insertion] != code:
                raise ValueError(f"The supplied {insertion} conflicts with the explicit residue set.")
        return first, last
    if not row.get("start"):
        raise ValueError("Provide a start position or an explicit residue set.")
    start = _position(row["start"])
    end = _position(row["end"]) if row.get("end") else start
    first = row.get("start_insertion", "")
    last = row.get("end_insertion", "") if row.get("end") else first
    if not row.get("end") and row.get("end_insertion") not in (None, "", first):
        raise ValueError("An end insertion code requires its end position.")
    if (end, last) < (start, first):
        raise ValueError("The end precedes the start.")
    return (start, first), (end, last)


def _coordinates(row: dict[str, str]) -> dict:
    chain, model = row.get("chain", ""), row.get("model", "")
    if len(chain) > 128 or len(model) > 128:
        raise ValueError("Chain/model identifiers may contain at most 128 characters.")
    members = _members(row["residue_set"]) if row.get("residue_set") else []
    (start, first), (end, last) = _bounds(row, members)
    has_insertion = first or last or any(code for _, code in members)
    basis = row.get("coordinate_basis", "").lower()
    if not basis:
        if chain or model or has_insertion:
            raise ValueError("Specify coordinate_basis for structural coordinates.")
        basis = "sequence"
    if basis == "sequence":
        if start < 1 or end < 1 or has_insertion:
            raise ValueError("Sequence positions must be 1-based and cannot have insertion codes.")
    elif basis == "author":
        if "chain" not in row or chain in (".", "?") or model in ("", ".", "?"):
            raise ValueError("Author coordinates require a chain column and a model identifier.")
        if not all(re.fullmatch("[A-Za-z0-9]?", code) for code in (first, last)):
            raise ValueError("Insertion codes must be blank or one alphanumeric character.")
    else:
        raise ValueError("coordinate_basis must be sequence or author.")
    single = (start, first) == (end, last)
    kind = row.get("kind", "").lower()
    if members:
        if kind and kind != "discontinuous":
            raise ValueError("A residue set must have discontinuous kind.")
        kind = "discontinuous"
        length = len(members)
    else:
        kind = kind or ("residue" if single else "interval")
        if kind not in ("residue", "interval") or (kind == "residue" and not single):
            raise ValueError("Provide the explicit residue_set for a discontinuous candidate or check the kind.")
        length = end - start + 1 if basis == "sequence" or single else None
    sequence = row.get("sequence", "")
    if sequence and (not re.fullmatch("[A-Za-z]+", sequence) or (length is not None and len(sequence) != length)):
        raise ValueError("The peptide must contain residue letters and match its reported span.")
    geometry = {
        "chain": chain, "model": model, "coordinate_basis": basis, "kind": kind, "start": start,
        "end": end, "start_insertion": first, "end_insertion": last, "sequence": sequence.upper(),
    }
    if members:
        ordered = sorted(members)
        geometry["members"] = [f"{pos}^{code}" if code else str(pos) for pos, code in ordered]
        if sequence:
            letters = dict(zip(members, sequence.upper()))
            geometry["sequence"] = "".join(letters[member] for member in ordered)
    return geometry


def _target(value: str) -> str:
    if not isinstance(value, str) or not value.isprintable() or len(value) > 512 or value.strip() in ("", ".", "?"):
        raise ValueError("Supply a printable target ID of up to 512 characters.")
    return value.strip()


def _observation(row: dict[str, str], reported_candidates: bool, target_id: str | None) -> dict:
    target = _target(row["target"]) if "target" in row else target_id
    if target_id is not None and target != target_id:
        raise ValueError("The file target does not match the supplied target ID.")
    flag = row.get("called", "").lower()
    if flag and flag not in CALLS:
        raise ValueError("Expected an explicit true/false, yes/no or 1/0 call.")
    if reported_candidates and CALLS.get(flag) is False:
        raise ValueError("A candidate-only table contains a negative call.")
    return {
        "target": target, **_coordinates(row), "score": _score(row.get("score", "")),
        "called": CALLS.get(flag, True if reported_candidates else None),
    }


def parse_mapped(text: str, mapping: dict[str, str] | None = None, *, target_id: str | None = None) -> list[dict]:
    """Map logical fields to exact file headers. Positions are inclusive.

    Missing calls stay unknown unless table_type=reported_candidates explicitly
    describes the source as a table of already-called candidates. A residue_set
    lists same-chain members separated by semicolons, pipes, or commas. Use e.g.
    12^A for author insertion codes. Optional peptide letters follow member order.
    """
    if not text or len(text) > MAX_BYTES or len(text.encode("utf-8")) > MAX_BYTES:
        raise ValueError("Provide a nonempty result file of at most 10 MiB.")
    if target_id is not None:
        target_id = _target(target_id)
    if mapping is None:
        mapping = {}
    if (not isinstance(mapping, dict) or set(mapping) - {*FIELDS, "table_type"} or
            any(not isinstance(v, str) or not v or len(v) > 256 or not v.isprintable() for v in mapping.values())):
        raise ValueError("Invalid column mapping. Map supported field names to nonempty column names.")
    table_type = mapping.get("table_type", "observations")
    if table_type not in ("observations", "reported_candidates"):
        raise ValueError("table_type must be observations or reported_candidates.")
    stream = io.StringIO(text.removeprefix("\ufeff"), newline="")
    first_line = stream.readline()
    stream.seek(0)
    reader = csv.reader(stream, delimiter="\t" if "\t" in first_line else ",", strict=True)
    try:
        header = [name.strip() for name in next(reader, [])]
        indexes = _columns(header, mapping, target_id)
        rows = []
        member_count = 0
        for cells in reader:
            if not cells:
                continue
            if len(rows) >= MAX_ROWS:
                raise ValueError(f"At most {MAX_ROWS} result rows may be imported per file.")
            if len(cells) != len(header):
                raise ValueError(f"Row {reader.line_num} has a different number of fields than its header.")
            if any(len(cell) > 16_384 or (cell and not cell.isprintable()) for cell in cells):
                raise ValueError(f"Row {reader.line_num} has an oversized field or a control character.")
            try:
                row = _observation({key: cells[index].strip() for key, index in indexes.items()},
                                   table_type == "reported_candidates", target_id)
            except ValueError as exc:
                raise ValueError(f"Row {reader.line_num}: {exc}") from exc
            if row["score"] is not None:
                row["score_name"] = header[indexes["score"]]
            member_count += len(row.get("members", ()))
            if member_count > MAX_TOTAL_MEMBERS:
                raise ValueError(f"At most {MAX_TOTAL_MEMBERS} explicit residue-set members may be imported per file.")
            rows.append({**row, "source_row": reader.line_num})
        return rows
    except csv.Error as exc:
        raise ValueError(f"Malformed delimited file at row {reader.line_num}.") from exc
