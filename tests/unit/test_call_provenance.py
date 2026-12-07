import pytest

from app.jobs.service import validate_call_provenance
from app.schemas import ResidueCall, TargetResult, ToolResult


def output(revision="a" * 40, threshold_id="documented-rule"):
    call = ResidueCall(method_id="synthetic", method_version=revision, target_id="target",
                       canonical_pos=1, raw_score=0.2, positive=False, evaluated=True,
                       score_type="synthetic", threshold_config_id=threshold_id)
    return ToolResult(job_id="job", method_id="synthetic", status="succeeded",
                      target_results=(TargetResult(target_id="target", status="succeeded",
                                                   residue_calls=(call,)),),
                      parameter_snapshot={}, elapsed_seconds=0.0,
                      image_digest=None, model_versions={})


def test_actual_source_revision_must_match_recorded_call():
    with pytest.raises(ValueError, match="source revision"):
        validate_call_provenance(output(), {"revision": "b" * 40})


def test_explicit_threshold_rule_identity_cannot_be_substituted():
    with pytest.raises(ValueError, match="threshold identity"):
        validate_call_provenance(output(), {"revision": "a" * 40,
                                           "threshold_rule": {"id": "another-rule"}})


def test_valid_registered_provenance_is_accepted():
    validate_call_provenance(output(), {"revision": "a" * 40,
                                       "threshold_rule": {"id": "documented-rule"}})
