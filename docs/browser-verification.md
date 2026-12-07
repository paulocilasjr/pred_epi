# Live browser verification

Executed on 2026-12-07 against the actual application at
`http://127.0.0.1:8080`, with Playwright 1.56.0 and the installed Microsoft Edge
browser on this Windows workstation. The tests use the real authenticated API,
PostgreSQL-backed upload persistence and live registry, without HTTP mocks.
The local token is read from ignored `.env` and is not printed or put in URLs.

Final observed run: **3 passed in 167.47 seconds**.

- Multi-record synthetic FASTA upload: real preview, both records selected,
  20 registry entries, blocked submission when no predictor is ready, no
  horizontal overflow at 390-pixel viewport, and account clearing.
- Synthetic multichain PDB upload: real preview, no preselected antigen chains,
  explicit chain selection and experimental-origin selection. Submission remains
  blocked because no predictor is ready.
- Duplicate-header FASTA: real API rejection, visible error, no valid preview.

The initial run was blocked by missing `python-dotenv`; it was installed at
1.2.1. Subsequent attempts exposed timing-sensitive browser waits and an overly
strict label locator. Tests now await actual API responses and use the combobox's
accessible role. Earlier failures are not counted as successful tests.

```powershell
$env:PRED_EPI_BROWSER_TEST='1'
$env:PRED_EPI_BROWSER_EXECUTABLE='C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'
.venv/Scripts/python.exe -m pytest tests/e2e/test_browser_platform.py -q
```

On Linux, install the same Playwright version and its Chromium browser, omit the
Windows executable override, and run against the local Compose application.
The tests require explicit opt-in and intentionally skip in default unit runs.

These tests create synthetic uploads in the local development account. They do
not execute prediction models, test real successful result tables/downloads,
or satisfy the scientific FASTA/PDB real-inference E2E acceptance gate. The
two-column table has component and consensus tests, but live real-result browser
verification remains blocked until a predictor is qualified and safely integrated.

The application is subsequently rebuilt for proxy hardening and backend cleanup
migrations; a final verifier must distinguish this observed run from verification
of that newer image.
