"""Strict adapter for the inspected DiscoTope-3 revision, not a predictor."""
from __future__ import annotations

import csv
import math
from pathlib import Path
import sys

REVISION = "35d9f2e55f97eaba2a7acefbc394db58fb9670bc"
THRESHOLD = 0.90
THRESHOLD_ID = "discotope3-calibrated-ge-0.90"
REQUIRED_COLUMNS = {"pdb", "res_id", "residue", "DiscoTope-3.0_score",
                    "calibrated_score", "epitope", "alphafold_struc_flag"}


def validate_input(target, tool_input, structure_origin: str) -> None:
    if structure_origin not in {"solved", "alphafold"}:
        raise ValueError("Declare structure origin explicitly: solved or alphafold")
    if (tool_input.kind != "PDB" or tool_input.normalized_chain != "A"
            or tool_input.target_id != target.target_id or target.coordinate_basis == "fasta"):
        raise ValueError("DiscoTope requires a normalized selected single-chain PDB")
    observed = [residue for residue in target.residue_map if residue.observed]
    if len(tool_input.translation) != len(observed) or not observed:
        raise ValueError("Translation must cover every observed residue exactly once")
    for position, (item, residue) in enumerate(zip(tool_input.translation, observed), 1):
        if (item.tool_pos != position or item.target_id != target.target_id
                or item.canonical_pos != residue.canonical_pos or item.amino_acid != residue.amino_acid
                or item.author_chain != residue.author_chain or item.author_resseq != residue.author_resseq
                or item.insertion_code != residue.insertion_code or not item.observed
                or item.segment_id != residue.segment_id):
            raise ValueError("Translation differs from immutable target identity")
        atoms = [atom for atom in target.atom_records if atom.canonical_pos == residue.canonical_pos]
        if not {"N", "CA", "C"} <= {atom.atom_name for atom in atoms}:
            raise ValueError("DiscoTope requires complete N/CA/C backbone for each observed residue")
        if structure_origin == "alphafold" and any(not 0 <= atom.bfactor <= 100 for atom in atoms):
            raise ValueError("AlphaFold input requires pLDDT values between 0 and 100")
    # Reuse the platform serializer rather than trust an unrelated PDB payload.
    from backend.app.normalization.translation import for_tool
    if tool_input.text != for_tool(target, "PDB").text:
        raise ValueError("Normalized PDB differs from immutable target coordinates")


def _checked_threshold(threshold) -> float:
    if isinstance(threshold, bool) or not isinstance(threshold, (int, float)) or not math.isfinite(threshold):
        raise ValueError("DiscoTope threshold must be a finite number")
    return float(threshold)


def upstream_command(source: Path, pdb_path: Path, output: Path, models: Path,
                     structure_origin: str, *, python: str = sys.executable,
                     threshold: float = THRESHOLD) -> list[str]:
    if structure_origin not in {"solved", "alphafold"}:
        raise ValueError("Declare structure origin explicitly: solved or alphafold")
    return [python, str(source / "discotope3" / "main.py"),
            "--pdb_or_zip_file", str(pdb_path), "--struc_type", structure_origin,
            "--out_dir", str(output), "--models_dir", str(models),
            "--cpu_only", "--calibrated_score_epi_threshold", repr(_checked_threshold(threshold))]


def positive_runs(residue_calls: list[dict]) -> list[list[int]]:
    """Maximal runs of adjacent observed positive residues within one resolved segment."""
    runs: list[list[int]] = []
    current: list[dict] = []
    for call in residue_calls:
        extends = (current and call["canonical_pos"] == current[-1]["canonical_pos"] + 1
                   and call["segment_id"] == current[-1]["segment_id"])
        if call["positive"] is True and call["evaluated"]:
            if current and not extends:
                runs.append([item["canonical_pos"] for item in current])
                current = []
            current.append(call)
        elif current:
            runs.append([item["canonical_pos"] for item in current])
            current = []
    if current:
        runs.append([item["canonical_pos"] for item in current])
    return runs


def normalize(path: Path, target, tool_input, structure_origin: str,
              *, expected_pdb: str, threshold: float = THRESHOLD,
              candidate_policy: str = "residue_calls_only", raw_ref: str | None = None) -> dict:
    """Return TargetResult-compatible evidence; do not invent structural clusters.

    Upstream thresholds before formatting calibrated scores to five decimals.
    Preserve its boolean at the rounding boundary instead of re-thresholding a
    rounded value. Missing *unobserved* residues remain null, never negative;
    absent observed rows are an error, not successful partial output.
    """
    validate_input(target, tool_input, structure_origin)
    threshold = _checked_threshold(threshold)
    if candidate_policy not in {"residue_calls_only", "contiguous_positive_runs"}:
        raise ValueError("Unknown DiscoTope candidate policy")
    if candidate_policy != "residue_calls_only" and not raw_ref:
        raise ValueError("Derived candidates require a raw prediction reference")
    config_id = "discotope3-calibrated-ge-{:g}".format(threshold)
    calls = {}
    with path.open(newline="", encoding="utf-8") as stream:
        reader = csv.DictReader(stream)
        if (not reader.fieldnames or len(set(reader.fieldnames)) != len(reader.fieldnames)
                or not REQUIRED_COLUMNS <= set(reader.fieldnames)):
            raise ValueError("Unrecognized pinned DiscoTope CSV header")
        for row in reader:
            if None in row or any(value is None for value in row.values()):
                raise ValueError("Malformed DiscoTope CSV row")
            if row["pdb"] != expected_pdb:
                raise ValueError("Unexpected output structure or chain")
            if row["alphafold_struc_flag"] != ("1" if structure_origin == "alphafold" else "0"):
                raise ValueError("Output structure origin differs from requested origin")
            position = int(row["res_id"])
            if position < 1 or position > len(tool_input.translation) or position in calls:
                raise ValueError("Unknown or duplicate tool-relative position")
            item = tool_input.translation[position - 1]
            if row["residue"] != item.amino_acid:
                raise ValueError("Output amino acid differs from immutable target")
            raw = float(row["DiscoTope-3.0_score"])
            calibrated = float(row["calibrated_score"])
            if not math.isfinite(raw) or not 0 <= raw <= 1 or not math.isfinite(calibrated):
                raise ValueError("Nonfinite or invalid DiscoTope score")
            if row["epitope"] not in {"True", "False"}:
                raise ValueError("Invalid upstream epitope decision")
            positive = row["epitope"] == "True"
            if ((positive and calibrated < threshold - 0.0000051)
                    or (not positive and calibrated > threshold + 0.0000051)):
                raise ValueError("Upstream decision contradicts calibrated threshold")
            calls[position] = (calibrated, positive)
    if len(calls) != len(tool_input.translation):
        raise ValueError("Missing observed residue output; truncated output is not success")
    mapped = {item.canonical_pos: calls[item.tool_pos] for item in tool_input.translation}
    residue_calls = []
    for residue in target.residue_map:
        score, positive = mapped.get(residue.canonical_pos, (None, None))
        residue_calls.append({"method_id": "discotope3", "method_version": REVISION,
            "target_id": target.target_id, "canonical_pos": residue.canonical_pos,
            "raw_score": score, "positive": positive, "evaluated": residue.observed,
            "score_type": "calibrated_score", "threshold_config_id": config_id,
            "segment_id": residue.segment_id})
    candidates = []
    warnings = ["DiscoTope returns residue calls, not native discontinuous clusters; no clusters inferred.",
                "Native epitope flags preserve the unrounded calibrated >={:g} decision.".format(threshold)]
    if candidate_policy == "contiguous_positive_runs":
        candidates = [{"method_id": "discotope3", "target_id": target.target_id, "kind": "linear",
                       "canonical_residue_ids": run, "source": "derived_positive_run",
                       "raw_prediction_ref": raw_ref} for run in positive_runs(residue_calls)]
        warnings.append("Candidates are user-selected derived runs of adjacent positive residues, not DiscoTope clusters.")
    for call in residue_calls:
        call.pop("segment_id")
    return {"target_id": target.target_id, "status": "succeeded",
            "residue_calls": residue_calls, "candidates": candidates, "warnings": warnings}
