"""Synthetic logic tests; these do not establish any predictor's readiness."""
import csv
import io
import json
import random
from pathlib import Path

import pytest

from app.consensus import (
    PRIMARY_HEADERS, derive_positive_runs, discontinuous_overlaps, evidence_document,
    exact_matches, export_json, export_residue_tsv, export_table, primary_rows, shared_coverage,
)
from app.schemas import Candidate, RawFile, Residue, ResidueCall, Target, TargetResult, ToolResult


def target(target_id="record1", length=30, segments=None, chain=None, record=None):
    segments = segments or {}
    return Target(target_id=target_id, original_record_id=record or target_id,
                  sequence="A" * length, coordinate_basis="fasta" if chain is None else "observed",
                  model_id=None if chain is None else 2, chain_id=chain,
                  residue_map=tuple(Residue(target_id=target_id, canonical_pos=position, amino_acid="A",
                                            observed=chain is not None, author_chain=chain,
                                            author_resseq=None if chain is None else position - 2,
                                            insertion_code="A" if chain is not None and position == 3 else "",
                                            segment_id=segments.get(position, 0))
                                    for position in range(1, length + 1)))


def candidate(method="A", positions=(1, 2, 3), target_id="record1", kind="linear", source=None, score=None):
    return Candidate(method_id=method, target_id=target_id, kind=kind,
                     canonical_residue_ids=tuple(positions), source=source or (
                         "native_interval" if kind == "linear" else "native_cluster"),
                     raw_prediction_ref=f"{method}.json", native_score=score)


def call(position, *, method="A", target_id="record1", positive=True, evaluated=True, score=0.7):
    return ResidueCall(method_id=method, method_version="synthetic-v1", target_id=target_id,
                       canonical_pos=position, raw_score=score, positive=positive, evaluated=evaluated,
                       score_type="synthetic", threshold_config_id="synthetic-threshold")


def result(method="A", *, candidates=(), calls=(), status="succeeded", target_id="record1"):
    return ToolResult(job_id="job1", method_id=method, status=status,
                      target_results=(TargetResult(target_id=target_id, status="succeeded",
                                                   candidates=tuple(candidates), residue_calls=tuple(calls)),)
                      if status == "succeeded" else (),
                      parameter_snapshot={"test": True}, elapsed_seconds=0.01,
                      image_digest="sha256:" + "a" * 64, model_versions={"model": "synthetic-v1"},
                      raw_files=(RawFile(path=f"{method}.json", sha256="a" * 64, size_bytes=1),),
                      failure_reason=None if status == "succeeded" else "synthetic failure")


def normalized(groups):
    return [{"target": group.target_id, "kind": group.kind,
             "positions": list(group.canonical_residue_ids), "methods": list(group.method_ids)}
            for group in groups]


def ordered(rows):
    return sorted(rows, key=lambda row: (-len(row["methods"]), row["target"], row["positions"], row["kind"]))


GOLDEN = json.loads((Path(__file__).parents[1] / "fixtures" / "consensus-golden.json").read_text())["cases"]


@pytest.mark.parametrize("case", GOLDEN, ids=lambda case: case["name"])
def test_golden_consensus(case):
    candidates = [candidate(row["method"], row["positions"], row["target"], row["kind"]) for row in case["inputs"]]
    segments = {int(position): int(segment[1:]) for position, segment in case.get("segments", {}).items()}
    targets = [target(target_id, length=4 if segments else 30, segments=segments)
               for target_id in sorted({row["target"] for row in case["inputs"]})]
    assert normalized(exact_matches(candidates, targets)) == ordered(case["exact"])
    if "coverage" in case:
        assert normalized(shared_coverage(candidates, targets)) == ordered(case["coverage"])
    if "cluster_comparison" in case:
        comparison, = discontinuous_overlaps(candidates, targets)
        expected = case["cluster_comparison"]
        assert list(comparison.intersection) == expected["intersection"]
        assert list(comparison.union) == expected["union"]
        assert comparison.jaccard == expected["jaccard"]
        assert len(shared_coverage(candidates, targets)) == 1


def test_deterministic_distinct_support_and_native_provenance():
    candidates = [candidate("B", (2, 3), score=100.0), candidate("A", (1, 2, 3), score=-10.0),
                  candidate("C", (1, 2, 3), source="derived_positive_run"), candidate("A", (1, 2, 3))]
    expected = exact_matches(candidates, [target()])
    for seed in range(12):
        shuffled = candidates[:]
        random.Random(seed).shuffle(shuffled)
        assert exact_matches(shuffled, [target()]) == expected
    assert expected[0].method_ids == ("A", "C")
    assert expected[0].support_count == 2
    assert len(expected[0].evidence) == 3
    assert {item.native_score for group in expected for item in group.evidence} == {None, -10.0, 100.0}
    coverage = shared_coverage(candidates, [target()])
    assert coverage[0].canonical_residue_ids == (2, 3)
    assert coverage[0].method_ids == ("A", "B", "C")
    assert coverage[0].exact_method_ids == ("B",)
    assert expected[0].canonical_residue_ids == (1, 2, 3)


def test_same_peptide_different_positions_targets_and_kinds_do_not_merge():
    candidates = [candidate("A", (1, 2)), candidate("B", (4, 5)),
                  candidate("C", (1, 2), kind="discontinuous"), candidate("A", (1, 2), target_id="chainB")]
    groups = exact_matches(candidates, [target(), target("chainB")])
    assert len(groups) == 4
    assert all(group.support_count == 1 for group in groups)


def test_native_adjacent_intervals_remain_separate_but_coverage_is_derived():
    candidates = [candidate(positions=(1, 2)), candidate(positions=(3, 4))]
    assert len(exact_matches(candidates, [target()])) == 2
    merged, = shared_coverage(candidates, [target()])
    assert merged.canonical_residue_ids == (1, 2, 3, 4)
    assert merged.exact_method_ids == ()
    assert merged.view == "shared_coverage"
    assert len(merged.evidence) == 2


def test_coverage_splits_gaps_and_deduplicates_same_method_overlaps():
    candidates = [candidate(positions=(1, 2)), candidate(positions=(2, 3)), candidate(positions=(5,))]
    groups = shared_coverage(candidates, [target()])
    assert [group.canonical_residue_ids for group in groups] == [(1, 2, 3), (5,)]
    assert all(group.method_ids == ("A",) for group in groups)


def test_display_filters_do_not_modify_evidence():
    candidates = [candidate(), candidate("B"), candidate("C", (5,))]
    assert len(exact_matches(candidates, [target()], min_support=2)) == 1
    assert len(exact_matches(candidates, [target()])) == 2
    assert exact_matches(candidates, [target()], target_id="absent") == []
    assert len(candidates) == 3
    for minimum in (0, -1, True, 1.5):
        with pytest.raises(ValueError, match="positive integer"):
            exact_matches(candidates, [target()], min_support=minimum)


@pytest.mark.parametrize("function", [exact_matches, shared_coverage, discontinuous_overlaps])
def test_aggregation_rejects_untrusted_coordinates(function):
    with pytest.raises(ValueError, match="unknown"):
        function([candidate(target_id="unknown")], [target()])
    with pytest.raises(ValueError, match="outside"):
        function([candidate(positions=(31,))], [target()])
    with pytest.raises(ValueError, match="duplicate"):
        function([], [target(), target()])
    with pytest.raises(ValueError, match="segment"):
        function([candidate(positions=(1, 2))], [target(length=2, segments={2: 1})])


def test_cluster_comparison_keeps_disjoint_sets_and_target_boundaries():
    candidates = [candidate(positions=(1, 3), kind="discontinuous"),
                  candidate("B", (5, 7), kind="discontinuous"),
                  candidate("C", (1, 3), kind="discontinuous", target_id="other")]
    pair, = discontinuous_overlaps(candidates, [target(), target("other")])
    assert pair.intersection == ()
    assert pair.jaccard == 0.0
    assert shared_coverage(candidates, [target(), target("other")]) == []


def test_derived_runs_require_opt_in_and_split_masks_and_segments():
    calls = [call(1), call(2), call(3, positive=False), call(4),
             call(5, positive=None, evaluated=False, score=None), call(6), call(7), call(9),
             call(10, positive=None)]
    targets = [target(length=10, segments={position: 1 for position in range(7, 11)})]
    runs = derive_positive_runs(calls, targets, supported_methods={"A"}, raw_prediction_refs={"A": "A.json"})
    assert [run.canonical_residue_ids for run in runs] == [(1, 2), (4,), (6,), (7,), (9,)]
    assert all(run.source == "derived_positive_run" and run.native_score is None for run in runs)
    with pytest.raises(ValueError, match="documented"):
        derive_positive_runs(calls, targets, supported_methods=set(), raw_prediction_refs={"A": "A.json"})
    with pytest.raises(ValueError, match="reference"):
        derive_positive_runs(calls, targets, supported_methods={"A"}, raw_prediction_refs={})
    with pytest.raises(ValueError, match="duplicate"):
        derive_positive_runs([call(1), call(1)], targets, supported_methods={"A"}, raw_prediction_refs={"A": "A.json"})


@pytest.mark.parametrize("delimiter", [",", "\t"])
def test_exact_two_column_exports_and_spreadsheet_safety(delimiter):
    targets = [target(record=' =HYPERLINK("bad")\nrecord,\tname')]
    groups = exact_matches([candidate()], targets)
    text = export_table(groups, targets, delimiter=delimiter, method_names={"A": "+cmd"})
    rows = list(csv.reader(io.StringIO(text), delimiter=delimiter))
    assert tuple(rows[0]) == PRIMARY_HEADERS
    assert all(len(row) == 2 for row in rows)
    assert rows[1][0].startswith("' =HYPERLINK")
    assert rows[1][1] == "'+cmd"
    assert "record,\tname" in rows[1][0]
    assert tuple(primary_rows(groups, targets)[0]) == PRIMARY_HEADERS
    with pytest.raises(ValueError, match="delimiters"):
        export_table(groups, targets, delimiter=";")


def test_coordinate_labels_author_insertions_and_derived_annotation():
    targets = [target("chain", chain="A")]
    cluster, = exact_matches([candidate(positions=(1, 3, 5), target_id="chain", kind="discontinuous")], targets)
    label = primary_rows([cluster], targets)[0][PRIMARY_HEADERS[0]]
    assert "model 2 / chain A" in label
    assert "A:-1, A:1A, A:3 | discontinuous" in label
    derived = candidate(target_id="chain", source="derived_positive_run")
    assert "derived candidate region" in primary_rows(exact_matches([derived], targets), targets)[0][PRIMARY_HEADERS[0]]
    assert "derived overlap" in primary_rows(shared_coverage([derived], targets), targets)[0][PRIMARY_HEADERS[0]]


def test_audit_keeps_native_scores_parameters_masks_and_family_metadata():
    calls = [call(1), call(2, positive=False, score=-20.0),
             call(3, positive=None, evaluated=False, score=None), call(4, positive=None)]
    results = [result(candidates=[candidate(positions=(1,), score=500.0)], calls=calls),
               result("B", candidates=[candidate("B", (1,), score=0.1)])]
    document = evidence_document(results, [target(length=5)], method_families={"A": "family", "B": "family"})
    group, = document["exact"]
    assert group["support_count"] == 2 and group["method_family_count"] == 1
    assert {evidence["native_score"] for evidence in group["evidence"]} == {500.0, 0.1}
    states = [row["evaluation_state"] for row in document["residue_evidence"] if row["method_id"] == "A"]
    assert states == ["positive", "negative", "not_evaluated", "evaluated_without_decision", "not_evaluated"]
    assert document["tool_results"][0]["parameter_snapshot"] == {"test": True}
    assert document["targets"][0]["residue_map"][0]["canonical_pos"] == 1
    assert json.loads(export_json(results, [target(length=5)], method_families={"A": "family", "B": "family"})) == document
    tsv_rows = list(csv.DictReader(io.StringIO(export_residue_tsv(results, [target(length=5)])), delimiter="\t"))
    assert len(tsv_rows) == 10
    assert tsv_rows[1]["evaluation_state"] == "negative"
    assert float(tsv_rows[1]["raw_score"]) == -20.0
    assert tsv_rows[2]["positive"] == "" and tsv_rows[2]["evaluated"] == "false"
    assert json.loads(tsv_rows[0]["parameter_snapshot"]) == {"test": True}
    assert json.loads(tsv_rows[0]["raw_files"])[0]["path"] == "A.json"


def test_empty_success_is_not_failed_or_no_success():
    assert evidence_document([], [target()])["state"] == "no_success"
    failed = evidence_document([result(status="failed")], [target()])
    assert failed["state"] == "no_success" and failed["failed_count"] == 1
    empty = evidence_document([result(), result("B", status="skipped")], [target()])
    assert empty["state"] == "no_candidates" and empty["successful_count"] == 1
    assert empty["skipped_count"] == 1
    assert empty["exact"] == empty["coverage"] == []
    assert export_table([], [target()]).strip() == ",".join(PRIMARY_HEADERS)


def test_method_counts_deduplicate_targets_but_keep_task_counts():
    document = evidence_document([result(), result(target_id="other")], [target(), target("other")])
    assert document["successful_count"] == 1
    assert document["task_status_counts"]["succeeded"] == 2
    assert document["method_status_counts"]["succeeded"] == 1


def test_audit_rejects_duplicate_attempts_cross_job_and_contradictory_calls():
    with pytest.raises(ValueError, match="duplicate method/target"):
        evidence_document([result(), result()], [target()])
    with pytest.raises(ValueError, match="across jobs"):
        evidence_document([result(), result("B").model_copy(update={"job_id": "job2"})], [target()])
    with pytest.raises(ValueError, match="contradicts"):
        evidence_document([result(candidates=[candidate()], calls=[call(1, positive=False)])], [target()])
