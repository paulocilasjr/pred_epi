"""Stable repeat-fixture identities without losing original FASTA headers."""

import pytest

from app.normalization import UploadValidationError, parse_upload


def test_exact_reupload_retains_target_and_residue_identities():
    data = b">first\nACDEFG\n>second\nACDEFG\n"
    first = parse_upload(data, "original.fasta")
    second = parse_upload(data, "renamed.fa")
    assert first.targets == second.targets
    assert first.targets[0].target_id != first.targets[1].target_id
    for target in first.targets:
        assert all(residue.target_id == target.target_id for residue in target.residue_map)


def test_distinct_upload_content_has_distinct_target_identity():
    first = parse_upload(b">first\nACDE\n", "input.fa")
    second = parse_upload(b">first\nACDF\n", "input.fa")
    assert first.targets[0].target_id != second.targets[0].target_id


def test_original_header_spacing_and_original_bytes_are_preserved():
    data = b">  original description  \nACDE\n"
    uploaded = parse_upload(data, "input.fa")
    assert uploaded.original_bytes == data
    assert uploaded.targets[0].original_record_id == "  original description  "


def test_spacing_does_not_disguise_duplicate_headers():
    with pytest.raises(UploadValidationError, match="duplicate header"):
        parse_upload(b">first\nACDE\n> first \nACDF\n", "input.fa")


def test_case_normalization_is_explicit_and_does_not_mutate_upload():
    data = b">record\nacde\n"
    uploaded = parse_upload(data, "input.fa")
    assert uploaded.targets[0].sequence == "ACDE"
    assert uploaded.original_bytes == data
    assert any("Lowercase" in warning for warning in uploaded.warnings)
