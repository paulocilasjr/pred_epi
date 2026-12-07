"""Read pinned EpiDope output without importing its legacy ML dependencies.

Kept compatible with Python 3.6 for the isolated predictor's JSON sidecar.
The .csv outputs are TSV; native regions are not the > threshold residue mask.
"""
import csv
import math
from pathlib import Path
import re

REVISION = "820e4bc90e533d6ab656f33375aa34eb81ccca8b"
THRESHOLD = 0.818
MIN_NATIVE_LENGTH = 9
SCORE_HEADER = ["position", "aminoacid", "score"]
INTERVAL_HEADER = ["#Gene_ID", "start", "end", "sequence", "score"]
SAFE_ALIAS = re.compile(r"target_[0-9]+\Z")
AMINO_ACIDS = frozenset("ACDEFGHIKLMNPQRSTVWY")


def _rows(path, header):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Missing or symlinked EpiDope output: " + str(path))
    with path.open(newline="", encoding="utf-8") as stream:
        reader = csv.reader(stream, delimiter="\t")
        if next(reader, None) != header:
            raise ValueError("Unrecognized pinned EpiDope TSV header: " + path.name)
        for row in reader:
            if len(row) != len(header) or any(value == "" for value in row):
                raise ValueError("Malformed EpiDope TSV row: " + path.name)
            yield row


def _probability(text):
    value = float(text)
    if not math.isfinite(value) or not 0 <= value <= 1:
        raise ValueError("Nonfinite or out-of-range EpiDope score")
    return value


def _position(text):
    if not re.fullmatch(r"[1-9][0-9]*", text):
        raise ValueError("EpiDope coordinates must be 1-based positive integers")
    return int(text)


def read_outputs(directory, sequences):
    """Validate every score and preserve actual native intervals, not FAA slices.

`sequences` maps safe internal FASTA aliases to trusted immutable sequences.
The completeness check detects lost rows/regions; it does not emit predictions.
"""
    directory = Path(directory)
    if directory.is_symlink() or (directory / "epidope").is_symlink():
        raise ValueError("EpiDope output directories cannot be symlinks")
    if not sequences or any(not SAFE_ALIAS.fullmatch(alias) for alias in sequences):
        raise ValueError("Expected safe internal EpiDope target aliases")
    parsed = {}
    for alias, sequence in sequences.items():
        if not sequence or not set(sequence) <= AMINO_ACIDS:
            raise ValueError("Unsupported EpiDope sequence")
        scores = []
        for row in _rows(directory / "epidope" / (alias + ".csv"), SCORE_HEADER):
            position = _position(row[0])
            if position != len(scores) + 1 or position > len(sequence):
                raise ValueError("Duplicate, missing or out-of-range EpiDope position")
            if row[1] != sequence[position - 1]:
                raise ValueError("EpiDope amino acid differs from immutable target")
            scores.append(_probability(row[2]))
        if len(scores) != len(sequence):
            raise ValueError("Truncated EpiDope residue scores")
        parsed[alias] = {"sequence": sequence, "scores": scores,
                         "residue_mask": [score > THRESHOLD for score in scores],
                         "native_intervals": []}

    for row in _rows(directory / "predicted_epitopes.csv", INTERVAL_HEADER):
        alias, start_text, end_text, sequence, mean_text = row
        if alias not in parsed:
            raise ValueError("Unknown EpiDope native interval target")
        start, end = _position(start_text), _position(end_text)
        result = parsed[alias]
        if end > len(result["sequence"]) or end - start + 1 < MIN_NATIVE_LENGTH:
            raise ValueError("Invalid EpiDope native interval bounds or minimum length")
        if sequence != result["sequence"][start - 1:end]:
            raise ValueError("EpiDope native interval sequence mismatch")
        scores = result["scores"][start - 1:end]
        if any(score < THRESHOLD for score in scores):
            raise ValueError("Native interval contradicts EpiDope >= threshold")
        mean = _probability(mean_text)
        if not math.isclose(mean, math.fsum(scores) / len(scores), rel_tol=1e-12, abs_tol=1e-12):
            raise ValueError("EpiDope native mean score mismatch")
        result["native_intervals"].append({"start": start, "end": end,
                                             "sequence": sequence, "score": mean})

    for result in parsed.values():
        expected = []
        start = None
        # A sentinel closes a terminal native region, including an all-positive target.
        for position, score in enumerate(result["scores"] + [-1.0], 1):
            if score >= THRESHOLD and start is None:
                start = position
            elif score < THRESHOLD and start is not None:
                if position - start >= MIN_NATIVE_LENGTH:
                    expected.append((start, position - 1))
                start = None
        actual = [(region["start"], region["end"]) for region in result["native_intervals"]]
        if actual != expected:
            raise ValueError("Missing, duplicate or nonmaximal EpiDope native intervals")
    return {"schema_version": 1, "source_revision": REVISION, "threshold": THRESHOLD,
            "residue_operator": ">", "native_operator": ">=",
            "minimum_native_length": MIN_NATIVE_LENGTH, "targets": parsed}


def normalize(directory, targets, aliases, raw_ref="raw/predicted_epitopes.csv"):
    """Build modern boundary records while retaining the two upstream decisions.

A native interval at exact threshold can contain a False strict residue call.
The shared semantic validator must support this native/derived distinction before
this adapter is wired into dispatch; never silently change either operator.
"""
    target_map = {target.target_id: target for target in targets}
    if (len(target_map) != len(targets) or len(aliases) != len(targets)
            or set(aliases.values()) != set(target_map)):
        raise ValueError("EpiDope aliases must map one-to-one to unique targets")
    if any(target.coordinate_basis != "fasta" for target in targets):
        raise ValueError("EpiDope adapter currently accepts FASTA targets only")
    data = read_outputs(directory, {alias: target_map[identifier].sequence
                                    for alias, identifier in aliases.items()})
    normalized = []
    for alias, identifier in aliases.items():
        target = target_map[identifier]
        result = data["targets"][alias]
        calls = [{"method_id": "epidope", "method_version": REVISION,
                  "target_id": identifier, "canonical_pos": position,
                  "raw_score": score, "positive": positive, "evaluated": True,
                  "score_type": "ensemble_mean_epitope_probability",
                  "threshold_config_id": "epidope-residue-gt-0.818"}
                 for position, (score, positive) in enumerate(
                     zip(result["scores"], result["residue_mask"]), 1)]
        candidates = []
        for region in result["native_intervals"]:
            positions = list(range(region["start"], region["end"] + 1))
            if len({target.residue_map[position - 1].segment_id for position in positions}) != 1:
                raise ValueError("Native EpiDope interval crosses an unresolved segment boundary")
            candidates.append({"method_id": "epidope", "target_id": identifier,
                               "kind": "linear", "canonical_residue_ids": positions,
                               "source": "native_interval", "native_score": region["score"],
                               "raw_prediction_ref": raw_ref})
        normalized.append({"target_id": identifier, "status": "succeeded",
                           "residue_calls": calls, "candidates": candidates,
                           "warnings": ["Native regions use >=0.818 and minimum length 9; "
                                        "residue calls separately use >0.818."]})
    return normalized
