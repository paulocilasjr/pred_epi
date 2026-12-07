"""Synthetic platform evidence only; never counts as a predictor smoke test."""

import csv
import importlib.util
import io
from pathlib import Path

import pytest

from app.normalization import parse_upload
from app.schemas import Candidate, RawFile, TargetResult, ToolResult

SPEC = importlib.util.spec_from_file_location(
    "replay_report", Path(__file__).resolve().parents[2] / "scripts" / "replay_report.py"
)
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)


def fixture():
    target = parse_upload(b">synthetic\nACDEFG\n", "fixture.fa").targets[0]
    results = []
    for method, positions in (("A", (1, 2, 3, 4)), ("B", (2, 3, 4))):
        results.append(ToolResult(
            job_id="synthetic-job", method_id=method, status="succeeded",
            target_results=(TargetResult(target_id=target.target_id, status="succeeded",
                candidates=(Candidate(method_id=method, target_id=target.target_id,
                    kind="linear", canonical_residue_ids=positions, source="native_interval",
                    raw_prediction_ref="raw.csv"),)),),
            parameter_snapshot={}, elapsed_seconds=0.0, image_digest=None, model_versions={},
            raw_files=(RawFile(path="raw.csv", sha256="a" * 64, size_bytes=1),),
        ).model_dump(mode="json"))
    return {"targets": [target.model_dump(mode="json")], "tool_results": results}


def test_replay_keeps_two_columns_and_distinct_views():
    document = fixture()
    exact = list(csv.reader(io.StringIO(module.replay(document))))
    coverage = list(csv.reader(io.StringIO(module.replay(document, view="coverage"))))
    assert exact[0] == ["Epitope Candidate", "Software Matching the Candidate"]
    assert all(len(row) == 2 for row in exact + coverage)
    assert sorted(row[1] for row in exact[1:]) == ["A", "B"]
    assert sorted(row[1] for row in coverage[1:]) == ["A", "A; B"]


def test_replay_is_deterministic_for_same_committed_evidence():
    document = fixture()
    assert module.replay(document, format="json") == module.replay(document, format="json")


def test_replay_rejects_cross_job_results():
    document = fixture()
    document["tool_results"][1]["job_id"] = "different-job"
    with pytest.raises(ValueError, match="across jobs"):
        module.replay(document)


def test_replay_rejects_invalid_coordinates():
    document = fixture()
    document["tool_results"][0]["target_results"][0]["candidates"][0]["canonical_residue_ids"] = [99]
    with pytest.raises(ValueError, match="outside target"):
        module.replay(document)
