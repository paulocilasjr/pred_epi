"""Two-column reports and lossless per-method evidence exports."""
from __future__ import annotations

import csv
import io
import json
from collections import Counter
from collections.abc import Iterable, Mapping

from app.schemas import Target, ToolResult, validate_tool_result
from .core import ConsensusGroup, discontinuous_overlaps, exact_matches, shared_coverage, target_index

PRIMARY_HEADERS = ("Epitope Candidate", "Software Matching the Candidate")
DISCLAIMER = "Computational predictions, not experimentally validated epitopes. Agreement is not a calibrated probability."


def _label(group: ConsensusGroup, target: Target) -> str:
    identity = target.original_record_id
    if target.chain_id is not None:
        identity += f" / model {target.model_id} / chain {target.chain_id or '(blank)'}"
    # Internal identity disambiguates repeated record names across independent targets.
    identity += f" [{target.target_id}]"
    positions = group.canonical_residue_ids
    if group.kind == "linear":
        peptide = "".join(target.sequence[position - 1] for position in positions)
        label = f"{identity} | {positions[0]}-{positions[-1]} | {peptide}"
    else:
        coordinates = []
        for position in positions:
            residue = target.residue_map[position - 1]
            if residue.author_resseq is None:
                coordinates.append(f"canonical:{position}")
            else:
                coordinates.append(f"{residue.author_chain or '(blank)'}:{residue.author_resseq}{residue.insertion_code}")
        label = f"{identity} | {', '.join(coordinates)} | discontinuous"
    if group.view == "shared_coverage":
        label += " | derived overlap"
    elif any(candidate.source == "derived_positive_run" for candidate in group.evidence):
        label += " | derived candidate region" if all(
            candidate.source == "derived_positive_run" for candidate in group.evidence
        ) else " | native and derived candidate evidence"
    return label


def primary_rows(groups: Iterable[ConsensusGroup], targets: Iterable[Target], *,
                 method_names: Mapping[str, str] | None = None) -> list[dict[str, str]]:
    indexed = target_index(targets)
    names = method_names or {}
    rows = []
    for group in groups:
        if group.target_id not in indexed:
            raise ValueError("unknown group target")
        target = indexed[group.target_id]
        if not group.canonical_residue_ids or any(
            position < 1 or position > len(target.sequence) for position in group.canonical_residue_ids
        ):
            raise ValueError("group outside target coordinates")
        rows.append({PRIMARY_HEADERS[0]: _label(group, target),
                     PRIMARY_HEADERS[1]: "; ".join(names.get(method, method) for method in group.method_ids)})
    return rows


def _safe_cell(value) -> str:
    text = "" if value is None else str(value)
    if isinstance(value, (int, float)):
        return text
    # Quoting is not formula protection. Also guard leading whitespace/control bypasses.
    probe = text.lstrip("\ufeff \t\r\n\v\f\x00")
    if probe.startswith(("=", "+", "-", "@")) or text.startswith(("\t", "\r", "\n")):
        return "'" + text
    return text


def _delimited(headers, rows, delimiter):
    if delimiter not in {",", "\t"}:
        raise ValueError("only CSV and TSV delimiters are supported")
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, delimiter=delimiter, lineterminator="\n")
    writer.writerow(headers)
    for row in rows:
        writer.writerow([_safe_cell(row.get(header)) for header in headers])
    return stream.getvalue()


def export_table(groups: Iterable[ConsensusGroup], targets: Iterable[Target], *,
                 delimiter: str = ",", method_names: Mapping[str, str] | None = None) -> str:
    return _delimited(PRIMARY_HEADERS, primary_rows(groups, targets, method_names=method_names), delimiter)


def _validated_results(results, targets):
    targets = tuple(targets)
    target_index(targets)
    results = tuple(results)
    job_ids = {result.job_id for result in results}
    if len(job_ids) > 1:
        raise ValueError("cannot aggregate results across jobs")
    seen = set()
    for result in results:
        validate_tool_result(result, targets)
        for target_result in result.target_results:
            key = (result.method_id, target_result.target_id)
            if key in seen:
                raise ValueError("duplicate method/target result; choose the committed attempt before aggregation")
            seen.add(key)
    return results, targets


def _residue_evidence(results, targets):
    rows = []
    for result in sorted(results, key=lambda item: (item.method_id, tuple(t.target_id for t in item.target_results))):
        for target_result in sorted(result.target_results, key=lambda item: item.target_id):
            target = targets[target_result.target_id]
            calls = {call.canonical_pos: call for call in target_result.residue_calls}
            for residue in target.residue_map:
                call = calls.get(residue.canonical_pos)
                if call is None or not call.evaluated:
                    state = "not_evaluated"
                elif call.positive is True:
                    state = "positive"
                elif call.positive is False:
                    state = "negative"
                else:
                    state = "evaluated_without_decision"
                coverage = [candidate for candidate in target_result.candidates
                            if residue.canonical_pos in candidate.canonical_residue_ids]
                rows.append({**residue.model_dump(mode="json"),
                             "original_record_id": target.original_record_id,
                             "model_id": target.model_id, "chain_id": target.chain_id,
                             "coordinate_basis": target.coordinate_basis,
                             "method_id": result.method_id, "status": result.status,
                             "target_status": target_result.status,
                             "evaluation_state": state, "call_reported": call is not None,
                             "evaluated": call.evaluated if call else False,
                             "positive": call.positive if call else None,
                             "raw_score": call.raw_score if call else None,
                             "method_version": call.method_version if call else None,
                             "score_type": call.score_type if call else None,
                             "threshold_config_id": call.threshold_config_id if call else None,
                             "candidate_sources": sorted({candidate.source for candidate in coverage}),
                             "raw_prediction_refs": sorted({candidate.raw_prediction_ref for candidate in coverage}),
                             "parameter_snapshot": result.parameter_snapshot,
                             "image_digest": result.image_digest,
                             "model_versions": result.model_versions,
                             "failure_reason": target_result.failure_reason or result.failure_reason,
                             "warnings": [*result.warnings, *target_result.warnings],
                             "raw_files": [raw.model_dump(mode="json") for raw in result.raw_files]})
    return rows


def evidence_document(results: Iterable[ToolResult], targets: Iterable[Target], *,
                      method_families: Mapping[str, str] | None = None) -> dict:
    results, targets = _validated_results(results, targets)
    candidates = [candidate for result in results if result.status == "succeeded"
                  for target in result.target_results if target.status == "succeeded"
                  for candidate in target.candidates]
    exact = exact_matches(candidates, targets)
    coverage = shared_coverage(candidates, targets)
    families = method_families or {}

    def group_document(group):
        document = group.model_dump(mode="json")
        family_ids = sorted({families[method] for method in group.method_ids if method in families})
        document.update(method_families=family_ids, method_family_count=len(family_ids),
                        family_unknown_method_ids=[method for method in group.method_ids if method not in families])
        return document

    counts = Counter(result.status for result in results)
    method_counts = {status: len({result.method_id for result in results if result.status == status})
                     for status in ("succeeded", "failed", "skipped", "cancelled", "timed_out")}
    return {
        "schema_version": 1, "disclaimer": DISCLAIMER,
        "state": "no_success" if not counts["succeeded"] else "has_candidates" if candidates else "no_candidates",
        "task_status_counts": dict(sorted(counts.items())),
        "method_status_counts": method_counts,
        "successful_count": method_counts["succeeded"], "failed_count": method_counts["failed"],
        "skipped_count": method_counts["skipped"],
        "targets": [target.model_dump(mode="json") for target in targets],
        "tool_results": [result.model_dump(mode="json") for result in results],
        "exact": [group_document(group) for group in exact],
        "coverage": [group_document(group) for group in coverage],
        "discontinuous_overlaps": [overlap.model_dump(mode="json") for overlap in discontinuous_overlaps(candidates, targets)],
        "residue_evidence": _residue_evidence(results, target_index(targets)),
    }


def export_json(results: Iterable[ToolResult], targets: Iterable[Target], *,
                method_families: Mapping[str, str] | None = None) -> str:
    return json.dumps(evidence_document(results, targets, method_families=method_families),
                      ensure_ascii=True, allow_nan=False, sort_keys=True, indent=2)


RESIDUE_HEADERS = (
    "target_id", "original_record_id", "model_id", "chain_id", "coordinate_basis", "canonical_pos",
    "amino_acid", "author_chain", "author_resseq", "insertion_code", "observed", "segment_id", "altloc",
    "method_id", "method_version", "status", "target_status", "evaluation_state", "call_reported",
    "evaluated", "positive", "raw_score", "score_type", "threshold_config_id", "candidate_sources",
    "raw_prediction_refs", "parameter_snapshot", "image_digest", "model_versions", "failure_reason",
    "warnings", "raw_files",
)


def export_residue_tsv(results: Iterable[ToolResult], targets: Iterable[Target]) -> str:
    results, targets = _validated_results(results, targets)
    rows = _residue_evidence(results, target_index(targets))
    serialized = [{key: json.dumps(value, allow_nan=False, sort_keys=True)
                   if isinstance(value, (list, dict, bool)) else value for key, value in row.items()}
                  for row in rows]
    return _delimited(RESIDUE_HEADERS, serialized, "\t")
