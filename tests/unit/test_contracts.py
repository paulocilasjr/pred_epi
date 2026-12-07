from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pytest
from pydantic import ValidationError

from app.normalization import parse_upload
from app.schemas import Candidate, RawFile, ResidueCall, TargetResult, ToolResult, validate_tool_result


def target():
    return parse_upload(b">x\nACDE\n", "x.fa").targets[0]


def call(target_id, position=1, **changes):
    values = dict(method_id="method", method_version="pinned", target_id=target_id, canonical_pos=position,
                  raw_score=0.9, positive=True, evaluated=True, score_type="propensity", threshold_config_id="config-hash")
    values.update(changes)
    return ResidueCall(**values)


def candidate(target_id, positions=(1,), **changes):
    values = dict(method_id="method", target_id=target_id, kind="linear", canonical_residue_ids=positions,
                  source="native_interval", raw_prediction_ref="raw.csv")
    values.update(changes)
    return Candidate(**values)


def result(target_id, calls=(), candidates=(), **changes):
    values = dict(job_id="job", method_id="method", status="succeeded",
                  target_results=(TargetResult(target_id=target_id, status="succeeded", residue_calls=calls, candidates=candidates),),
                  parameter_snapshot={}, elapsed_seconds=0.1, image_digest=None, model_versions={},
                  raw_files=(RawFile(path="raw.csv", sha256="a" * 64, size_bytes=1),))
    values.update(changes)
    return ToolResult(**values)


def test_empty_success_is_valid_and_distinct_from_failure():
    trusted = target()
    empty = result(trusted.target_id)
    assert validate_tool_result(empty, [trusted]).status == "succeeded"
    failed = ToolResult(job_id="job", method_id="method", status="failed", parameter_snapshot={}, elapsed_seconds=0.0,
                        image_digest=None, model_versions={}, failure_reason="process exited 1")
    assert failed.status == "failed" and not failed.target_results
    with pytest.raises(ValidationError):
        result(trusted.target_id, status="failed")


def test_contract_roundtrip_and_generated_json_schema():
    trusted = target()
    output = result(trusted.target_id, calls=(call(trusted.target_id),), candidates=(candidate(trusted.target_id),))
    payload = output.model_dump_json()
    parsed = ToolResult.model_validate_json(payload)
    assert parsed == output
    assert validate_tool_result(parsed, [trusted], expected_job_id="job", expected_method_id="method") == output
    jsonschema.Draft202012Validator(ToolResult.model_json_schema()).validate(json.loads(payload))


@pytest.mark.parametrize("changes", [{"raw_score": float("nan")}, {"raw_score": float("inf")},
    {"canonical_pos": True}, {"canonical_pos": "1"}, {"raw_score": "0.5"}, {"positive": "false"},
    {"raw_score": None, "positive": False}, {"evaluated": False, "positive": False},
    {"evaluated": False, "positive": None, "raw_score": 0.2}])
def test_invalid_calls_rejected(changes):
    with pytest.raises(ValidationError):
        call("target", **changes)


def test_missing_score_remains_unknown():
    unknown = call("target", raw_score=None, positive=None, evaluated=False)
    assert unknown.positive is None
    evaluated_without_classification = call("target", raw_score=0.2, positive=None)
    assert evaluated_without_classification.evaluated


@pytest.mark.parametrize("positions,changes", [((1, 1), {}), ((2, 1), {}), ((), {}), ((1, 3), {}),
    ((1, 2), {"kind": "linear", "source": "native_cluster"}), ((1,), {"kind": "discontinuous", "source": "native_interval"})])
def test_invalid_candidate_shapes(positions, changes):
    with pytest.raises(ValidationError):
        candidate("target", positions, **changes)


def test_discontinuous_set_not_span():
    value = candidate("target", (1, 3, 4), kind="discontinuous", source="native_cluster")
    assert value.canonical_residue_ids == (1, 3, 4)


def test_duplicate_calls_and_wrong_methods_rejected():
    with pytest.raises(ValidationError, match="duplicate calls"):
        result("target", calls=(call("target"), call("target")))
    with pytest.raises(ValidationError, match="method ID"):
        result("target", calls=(call("target", method_id="wrong"),))


def test_unknown_target_out_of_bounds_and_job_mismatch():
    trusted = target()
    with pytest.raises(ValueError, match="unknown target"):
        validate_tool_result(result("different"), [trusted])
    with pytest.raises(ValueError, match="outside"):
        validate_tool_result(result(trusted.target_id, calls=(call(trusted.target_id, 5),)), [trusted])
    with pytest.raises(ValueError, match="job ID"):
        validate_tool_result(result(trusted.target_id), [trusted], expected_job_id="wrong")
    with pytest.raises(ValueError, match="method ID"):
        validate_tool_result(result(trusted.target_id), [trusted], expected_method_id="wrong")


def test_derived_candidate_requires_positive_evaluated_calls():
    trusted = target()
    derived = candidate(trusted.target_id, source="derived_positive_run")
    with pytest.raises(ValueError, match="explicit positive"):
        validate_tool_result(result(trusted.target_id, candidates=(derived,)), [trusted])
    with pytest.raises(ValueError, match="contradicts"):
        validate_tool_result(result(trusted.target_id, calls=(call(trusted.target_id, positive=False),), candidates=(derived,)), [trusted])
    validate_tool_result(result(trusted.target_id, calls=(call(trusted.target_id),), candidates=(derived,)), [trusted])


def test_segment_and_unobserved_gates():
    trusted = target()
    changed = trusted.model_dump()
    changed["residue_map"] = tuple({**residue.model_dump(), "segment_id": int(index > 0)} for index, residue in enumerate(trusted.residue_map))
    segmented = type(trusted).model_validate(changed)
    with pytest.raises(ValueError, match="segment"):
        validate_tool_result(result(trusted.target_id, candidates=(candidate(trusted.target_id, (1, 2)),)), [segmented])
    with pytest.raises(ValueError, match="unobserved"):
        validate_tool_result(result(trusted.target_id, calls=(call(trusted.target_id),)), [trusted], require_observed=True)


@pytest.mark.parametrize("path", ["../secret", "/tmp/file", "C:/file", "a\\file", "a//file", "./file", "a/../file", "a\x00b"])
def test_raw_path_traversal_rejected(path):
    with pytest.raises(ValidationError):
        RawFile(path=path, sha256="a" * 64, size_bytes=1)


def test_unmanifested_raw_reference_rejected():
    with pytest.raises(ValidationError, match="manifest"):
        result("target", candidates=(candidate("target", raw_prediction_ref="missing.csv"),))


def test_nonfinite_parameters_and_extra_fields_rejected():
    with pytest.raises(ValidationError):
        result("target", parameter_snapshot={"nested": [{"value": float("nan")}]})
    with pytest.raises(ValidationError):
        call("target", unauthorized="field")


def test_map_identity_mismatch_rejected():
    trusted = target()
    changed = trusted.model_dump()
    changed["residue_map"] = tuple({**residue.model_dump(), "target_id": "wrong"} for residue in trusted.residue_map)
    with pytest.raises(ValidationError, match="identity"):
        type(trusted).model_validate(changed)


def test_checked_in_schemas_equal_generated_contract():
    from app.schemas import Target
    root = Path(__file__).resolve().parents[2]
    for filename, model in [("tool-result.schema.json", ToolResult), ("target.schema.json", Target)]:
        document = json.loads((root / "contracts" / filename).read_text())
        assert document == model.model_json_schema()
        jsonschema.Draft202012Validator.check_schema(document)
