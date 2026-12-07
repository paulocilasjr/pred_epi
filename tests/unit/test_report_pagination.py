from app.api.reports import page_report


def test_primary_rows_and_evidence_remain_aligned_on_later_pages():
    report = {
        "view": "exact", "columns": ["Epitope Candidate", "Software Matching the Candidate"],
        "rows": [{"Epitope Candidate": str(index)} for index in range(5)],
        "evidence": [{"canonical_residue_ids": [index]} for index in range(5)],
        "state": "has_candidates", "discontinuous_overlaps": [],
    }
    page = page_report(report, 2, 2)
    assert [row["Epitope Candidate"] for row in page["rows"]] == ["2", "3"]
    assert [row["canonical_residue_ids"] for row in page["evidence"]] == [[2], [3]]
    assert page["total"] == 5
    assert page["offset"] == 2
    assert page["limit"] == 2
    assert len(report["rows"]) == len(report["evidence"]) == 5


def test_empty_page_preserves_result_state():
    report = {"rows": [], "evidence": [], "state": "no_success"}
    assert page_report(report, 0, 100)["state"] == "no_success"
