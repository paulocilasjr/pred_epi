"""Read native output tables as reported by the upstream writers."""
from __future__ import annotations

import csv
import io
import math
import re

FORMATS = {
    "bepipred3": {
        "label": "BepiPred 3.0",
        "hint": "Upload raw_output.csv. Positions follow row order within each accession. Both score columns are retained.",
        "accept": ".csv",
    },
    "epidope": {
        "label": "EpiDope",
        "hint": "Upload the tab-separated predicted_epitopes.csv. Each row is a reported interval with one-based inclusive coordinates.",
        "accept": ".csv,.tsv",
    },
    "discotope3": {
        "label": "DiscoTope 3.0",
        "hint": "Upload a per-structure *_discotope3.csv. Its original pdb label and tool-relative residue numbers are retained.",
        "accept": ".csv",
    },
    "graphbepi": {
        "label": "GraphBepi",
        "hint": "Upload the single-target CSV with resn, score and is epitope columns. Positions follow the tool's output row order.",
        "accept": ".csv",
        "requires_target": True,
    },
    "scannet": {
        "label": "ScanNet",
        "hint": "Upload the epitope-mode predictions CSV with Model, Chain, Residue Index, Sequence and Binding site probability columns.",
        "accept": ".csv",
        "requires_target": True,
    },
}

_BP = ("Accession", "Residue", "BepiPred-3.0 score", "BepiPred-3.0 linear epitope score")
_ED = ("#Gene_ID", "start", "end", "sequence", "score")
_DT_RAW = "DiscoTope-3.0_score"
_DT = {"pdb", "res_id", "residue", _DT_RAW, "alphafold_struc_flag"}
_DT_CALL = {"calibrated_score", "epitope"}
_GRAPH = ("resn", "score", "is epitope")
_SCAN = ("Model", "Chain", "Residue Index", "Sequence", "Binding site probability")
MAX_NATIVE_ROWS = 10_000


def _identifier(value: str) -> str:
    if not isinstance(value, str) or not value or len(value) > 512 or not value.isprintable() or value != value.strip():
        raise ValueError("Invalid target identifier")
    return value


def _position(value: str) -> int:
    if not re.fullmatch(r"[1-9][0-9]{0,8}", value):
        raise ValueError("Expected a positive one-based position")
    return int(value)


def _score(value: str, *, probability: bool = False) -> float:
    try:
        result = float(value)
    except ValueError:
        raise ValueError("Invalid numeric score") from None
    if not math.isfinite(result) or (probability and not 0 <= result <= 1):
        raise ValueError("Nonfinite or out-of-range score")
    return result


def _sequence(value: str, length: int) -> str:
    if len(value) != length or not re.fullmatch(r"[A-Z]+", value):
        raise ValueError("Residue letters must match the coordinate span")
    return value


def _flag(value: str) -> bool:
    if value not in {"True", "False"}:
        raise ValueError("Invalid native epitope flag")
    return value == "True"


def _scannet_index(value: str) -> tuple[int, str]:
    match = re.fullmatch(r"([+-]?[0-9]{1,9})([A-Za-z]?)", value)
    if not match:
        raise ValueError("Unsupported ScanNet residue index")
    return int(match[1]), match[2]


def _optional_label(value: str) -> str:
    # The writer uses a space when a model or chain label is absent.
    return "" if value in ("", " ") else _identifier(value)


def _check_header(tool_id: str, header: tuple[str, ...]) -> None:
    if tool_id == "discotope3":
        names = set(header)
        valid = (len(header) == len(names) and _DT <= names
                 and names <= _DT | _DT_CALL | {"rsa", "pLDDTs", "length"}
                 and (not names.intersection(_DT_CALL) or _DT_CALL <= names))
    else:
        valid = header == {"bepipred3": _BP, "epidope": _ED, "graphbepi": _GRAPH, "scannet": _SCAN}[tool_id]
    if not valid:
        raise ValueError(f"Unrecognized {FORMATS[tool_id]['label']} output header")


def parse_native(tool_id: str, text: str, *, target_id: str | None = None) -> list[dict]:
    """Keep native calls and scores with the coordinates actually available in the file."""
    if tool_id not in FORMATS:
        raise ValueError("Unknown native output format")
    if FORMATS[tool_id].get("requires_target"):
        if not target_id:
            raise ValueError("Supply the target identifier used for this output file")
        target_id = _identifier(target_id)
    elif target_id is not None:
        raise ValueError("This output already reports its target identifier")
    if len(text) > 10 * 1024 * 1024 or "\x00" in text:
        raise ValueError("Invalid or oversized native output")
    stream = io.StringIO(text.removeprefix("\ufeff"), newline="")
    reader = csv.reader(stream, delimiter="\t" if tool_id == "epidope" else ",", strict=True)
    rows: list[dict] = []
    seen = set()
    offsets: dict[str, int] = {}
    previous_target = None
    try:
        header = tuple(next(reader, ()))
        _check_header(tool_id, header)
        for record, values in enumerate(reader, start=2):
            if not values:
                continue
            if len(rows) >= MAX_NATIVE_ROWS:
                raise ValueError(f"At most {MAX_NATIVE_ROWS:,} rows are supported per file")
            if len(values) != len(header):
                raise ValueError("Unexpected number of columns")
            fields = dict(zip(header, values))
            extra_scores = {}
            chain = model = insertion = ""
            basis = "sequence"
            if tool_id == "epidope":
                target = _identifier(fields["#Gene_ID"])
                start, end = _position(fields["start"]), _position(fields["end"])
                sequence = _sequence(fields["sequence"], end - start + 1)
                score_name = "score"
                score = _score(fields[score_name], probability=True)
                called = True
            elif tool_id == "bepipred3":
                target = _identifier(fields["Accession"])
                if target != previous_target and target in offsets:
                    raise ValueError("Non-contiguous accession has ambiguous row positions")
                start = end = offsets.get(target, 0) + 1
                offsets[target] = start
                previous_target = target
                sequence = _sequence(fields["Residue"], 1)
                score_name = _BP[2]
                score = _score(fields[score_name], probability=True)
                extra_scores[_BP[3]] = _score(fields[_BP[3]])
                called = None
            elif tool_id == "graphbepi":
                target = target_id
                basis = "graphbepi_row"
                start = end = len(rows) + 1
                sequence = _sequence(fields["resn"], 1)
                score_name = "score"
                score = _score(fields[score_name], probability=True)
                called = _flag(fields["is epitope"])
            elif tool_id == "scannet":
                target = target_id
                basis = "scannet_reported"
                model, chain = _optional_label(fields["Model"]), _optional_label(fields["Chain"])
                start, insertion = _scannet_index(fields["Residue Index"])
                end = start
                sequence = _sequence(fields["Sequence"], 1)
                score_name = _SCAN[4]
                score = _score(fields[score_name], probability=True)
                called = None
            else:
                # The pdb label may encode multiple identifiers. Splitting it would
                # invent author chain/model values that the table does not specify.
                target = _identifier(fields["pdb"])
                basis = "discotope3_relative"
                start = end = _position(fields["res_id"])
                sequence = _sequence(fields["residue"], 1)
                if fields["alphafold_struc_flag"] not in {"0", "1"}:
                    raise ValueError("Invalid structure-origin flag")
                score_name = _DT_RAW
                score = _score(fields[score_name], probability=True)
                called = None
                if "epitope" in fields:
                    called = _flag(fields["epitope"])
                    extra_scores[_DT_RAW] = score
                    score_name = "calibrated_score"
                    score = _score(fields[score_name])

            identity = (target, model, chain, start, end, insertion)
            if identity in seen:
                raise ValueError("Duplicate target coordinates")
            seen.add(identity)
            row = {
                "target": target, "chain": chain, "model": model, "start": start, "end": end,
                "start_insertion": insertion, "end_insertion": insertion, "coordinate_basis": basis,
                "kind": "interval" if tool_id == "epidope" else "residue",
                "sequence": sequence, "score": score, "called": called,
                "score_name": score_name, "extra_scores": extra_scores, "source_row": record,
            }
            if tool_id == "discotope3":
                row["structure_origin"] = "alphafold" if fields["alphafold_struc_flag"] == "1" else "solved"
            if tool_id == "scannet":
                row["native_position"] = fields["Residue Index"]
            rows.append(row)
    except (csv.Error, ValueError) as exc:
        raise ValueError(f"{FORMATS[tool_id]['label']}, line {max(1, reader.line_num)}: {exc}") from None
    if not rows and tool_id != "epidope":
        raise ValueError(f"{FORMATS[tool_id]['label']} output has no residue rows")
    return rows
