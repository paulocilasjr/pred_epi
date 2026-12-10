"""Normalize the pinned BepiPred-3 raw CSV, never substitute a predictor."""
from __future__ import annotations

import csv
import math
from pathlib import Path

REVISION = "98bedf2471e04766c981585180c20da7961c6804"
THRESHOLD = 0.1512
HEADER = ["Accession", "Residue", "BepiPred-3.0 score", "BepiPred-3.0 linear epitope score"]


def normalize(path: Path, targets: list, aliases: dict[str, str], raw_ref: str,
              threshold: float = THRESHOLD) -> list[dict]:
    if not isinstance(threshold, (int, float)) or isinstance(threshold, bool) or not 0 <= threshold <= 1:
        raise ValueError("BepiPred-3 threshold must be a probability in [0, 1]")
    config_id = f"bepipred3-vt-ge-{threshold:g}"
    target_map = {target.target_id: target for target in targets}
    rows = {identifier: [] for identifier in target_map}
    with path.open(newline="", encoding="utf-8") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != HEADER:
            raise ValueError("Unrecognized pinned BepiPred-3 CSV header")
        for row in reader:
            if None in row or any(value is None for value in row.values()):
                raise ValueError("Malformed BepiPred-3 row")
            identifier = aliases.get(row["Accession"])
            if identifier not in target_map:
                raise ValueError("Unknown output accession")
            target = target_map[identifier]
            position = len(rows[identifier]) + 1
            if position > len(target.sequence) or row["Residue"] != target.sequence[position - 1]:
                raise ValueError("Output amino acid or sequence length differs from immutable target")
            score = float(row["BepiPred-3.0 score"])
            rolling = float(row["BepiPred-3.0 linear epitope score"])
            if not math.isfinite(score) or not 0 <= score <= 1 or not math.isfinite(rolling):
                raise ValueError("Nonfinite or out-of-range BepiPred-3 probability")
            rows[identifier].append({"method_id": "bepipred3", "method_version": REVISION,
                "target_id": identifier, "canonical_pos": position, "raw_score": score,
                "positive": score >= threshold, "evaluated": True,
                "score_type": "ensemble_mean_unsmoothed_probability",
                "threshold_config_id": config_id})
    results = []
    for identifier, target in target_map.items():
        calls = rows[identifier]
        if len(calls) != len(target.sequence):
            raise ValueError("Truncated/missing BepiPred-3 output; partial scoring is not accepted")
        candidates, run = [], []

        def finish() -> None:
            if run:
                candidates.append({"method_id": "bepipred3", "target_id": identifier,
                    "kind": "linear", "canonical_residue_ids": list(run),
                    "source": "derived_positive_run", "raw_prediction_ref": raw_ref})
                run.clear()

        for call, residue in zip(calls, target.residue_map):
            if run and target.residue_map[run[-1] - 1].segment_id != residue.segment_id:
                finish()
            if call["positive"]:
                run.append(call["canonical_pos"])
            else:
                finish()
        finish()
        results.append({"target_id": identifier, "status": "succeeded",
                        "residue_calls": calls, "candidates": candidates})
    return results
