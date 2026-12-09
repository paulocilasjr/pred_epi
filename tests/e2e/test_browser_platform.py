"""Live browser checks with real API uploads, but no predictor inference claims."""

import json
import os
from pathlib import Path

import pytest


pytestmark = pytest.mark.skipif(
    os.environ.get("PRED_EPI_BROWSER_TEST") != "1",
    reason="Explicit live local browser opt-in required",
)
ROOT = Path(__file__).resolve().parents[2]


def local_token():
    # Load locally; never print credentials or include them in test assertion output.
    from dotenv import dotenv_values
    tokens = json.loads(dotenv_values(ROOT / ".env")["PRED_EPI_TOKENS"])
    return tokens["local"]


@pytest.fixture
def page():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as playwright:
        executable = os.environ.get("PRED_EPI_BROWSER_EXECUTABLE")
        browser = playwright.chromium.launch(headless=True, executable_path=executable)
        context = browser.new_context(viewport={"width": 1280, "height": 900})
        tab = context.new_page()
        tab.set_default_timeout(60000)
        tab.goto("http://127.0.0.1:8080/", wait_until="networkidle")
        tab.get_by_label("Access token", exact=True).fill(local_token())
        with tab.expect_response(lambda response: response.url.endswith("/api/v1/tools")) as connected:
            tab.get_by_role("button", name="Connect", exact=True).click()
        assert connected.value.status == 200
        tab.get_by_role("button", name="Clear account", exact=True).wait_for()
        yield tab
        context.close()
        browser.close()


def test_real_multi_fasta_preview_blocked_tools_and_responsive_layout(page):
    from playwright.sync_api import expect
    expect.set_options(timeout=30000)
    page.get_by_role("button", name="Local prediction jobs").click()
    page.get_by_label("Choose a FASTA or PDB file", exact=True).set_input_files({
        "name": "synthetic-multi.fasta", "mimeType": "text/plain",
        "buffer": b">synthetic-first\nACDEFGHIK\n>synthetic-second\nLMNPQRSTV\n",
    })
    expect(page.get_by_role("heading", name="FASTA preview", exact=True)).to_be_visible()
    preview = page.get_by_role("region", name="Validated preview", exact=True)
    expect(preview.get_by_role("checkbox")).to_have_count(2)
    expect(preview.get_by_role("checkbox").nth(0)).to_be_checked()
    expect(page.get_by_role("button", name="Run local predictions", exact=True)).to_be_disabled()
    expect(page.get_by_text("No local predictors are ready.", exact=False)).to_be_visible()
    assert page.locator(".tool").count() == 20
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    page.get_by_role("button", name="Clear account", exact=True).click()
    expect(page.get_by_label("Choose a FASTA or PDB file", exact=True)).to_be_disabled()


def test_compare_two_uploaded_output_files_and_download(page):
    from playwright.sync_api import expect
    expect(page.get_by_role("button", name="Compare existing outputs")).to_have_attribute("aria-pressed", "true")
    page.get_by_role("checkbox", name="EpiDope", exact=True).check()
    page.get_by_role("checkbox", name="ABCpred", exact=True).check()
    native = b"#Gene_ID\tstart\tend\tsequence\tscore\nsample\t1\t9\tACDEFGHIK\t0.9\n"
    mapped = b"target,start,end,sequence,called,score\nsample,1,9,ACDEFGHIK,true,3.2\n"
    for tool, data in (("EpiDope", native), ("ABCpred", mapped)):
        page.get_by_label(tool + " output file", exact=True).set_input_files({
            "name": tool + ".csv", "mimeType": "text/csv", "buffer": data})
    page.get_by_role("button", name="Compare uploaded outputs").click()
    table = page.get_by_role("table", name="Imported candidates")
    expect(table).to_contain_text("ACDEFGHIK")
    expect(table).to_contain_text("2 reporting tools")
    with page.expect_download() as event:
        page.get_by_role("button", name="Download full report (JSON)").click()
    report = json.loads(Path(event.value.path()).read_text(encoding="utf-8"))
    assert len(report["candidates"]) == 1
    assert report["candidates"][0]["methods"] == ["abcpred", "epidope"]
    assert {obs["score"] for obs in report["observations"]} == {0.9, 3.2}
    assert len(report["files"]) == 2


def synthetic_pdb():
    lines = []
    for serial, chain, offset in ((1, "A", 0.0), (2, "B", 10.0)):
        lines.append(f"ATOM  {serial:5d}  CA  ALA {chain}{1:4d}    {offset:8.3f}{0.0:8.3f}{0.0:8.3f}{1.0:6.2f}{20.0:6.2f}           C  ")
        lines.append("TER")
    return ("\n".join(lines) + "\nEND\n").encode("ascii")


def test_real_multichain_pdb_requires_explicit_chain_selection(page):
    from playwright.sync_api import expect
    expect.set_options(timeout=30000)
    page.get_by_role("button", name="Local prediction jobs").click()
    with page.expect_response(lambda response: response.url.endswith("/api/v1/uploads")) as uploaded:
        page.get_by_label("Choose a FASTA or PDB file", exact=True).set_input_files({
            "name": "synthetic-chains.pdb", "mimeType": "text/plain", "buffer": synthetic_pdb(),
        })
    assert uploaded.value.status == 201, uploaded.value.json()
    expect(page.get_by_role("heading", name="PDB preview", exact=True)).to_be_visible()
    preview = page.get_by_role("region", name="Validated preview", exact=True)
    expect(preview.get_by_role("checkbox")).to_have_count(2)
    expect(preview.get_by_role("checkbox").nth(0)).not_to_be_checked()
    expect(preview.get_by_role("checkbox").nth(1)).not_to_be_checked()
    preview.get_by_role("checkbox").nth(0).check()
    page.get_by_role("combobox", name="Structure origin").select_option("experimental")
    expect(preview.get_by_role("checkbox").nth(0)).to_be_checked()
    expect(preview.get_by_role("checkbox").nth(1)).not_to_be_checked()
    expect(page.get_by_role("button", name="Run local predictions", exact=True)).to_be_disabled()


def test_duplicate_fasta_headers_rejected_by_real_api(page):
    from playwright.sync_api import expect
    page.get_by_role("button", name="Local prediction jobs").click()
    page.get_by_label("Choose a FASTA or PDB file", exact=True).set_input_files({
        "name": "duplicate.fa", "mimeType": "text/plain", "buffer": b">same\nACDE\n>same\nFGHI\n",
    })
    expect(page.get_by_role("alert")).to_contain_text("duplicate header")
    expect(page.get_by_role("heading", name="FASTA preview", exact=True)).to_have_count(0)
