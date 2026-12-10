# Compare epitope tool outputs

Upload final results from the tools you used and compare their reported candidates in one table. Each result retains its tool, file hash, source row, scores and coordinate system. Imports work independently of predictor installation and readiness. The separate local prediction workflow currently has zero qualified predictors.

## Start the platform

Prerequisites: Linux containers, Docker Compose, Python 3.11, and optional GNU Make. The UI build runs with pinned Node 24 in Docker; host Node 18 is not used. Native Linux qualification and GPU tests remain separate release gates.

```sh
python scripts/configure.py
make doctor
make build
make up
```

`configure.py` creates an ignored `.env` without printing tokens. Read its `PRED_EPI_TOKENS` JSON locally and enter the `local` account's token in the UI. Do not paste credentials into issues or chat. Restrict Windows file ACLs to your account; POSIX mode 0600 alone does not enforce Windows ACLs. Separate users require distinct names and tokens in this JSON. Restart API/orchestrator after credential changes. Tokens remain in browser memory only and clear on reload.

Open **http://127.0.0.1:8080**. Only this loopback port is exposed; the API is behind the proxy. `GET /health/ready` checks DB/broker/registry and reports the ready-tool count separately. Do not publish this HTTP port or use it as a multi-user public deployment without TLS, identity lifecycle and an independent security review.

On PowerShell, start the same services without Make.

```powershell
python scripts/configure.py
python scripts/doctor.py
python scripts/deploy.py build
python scripts/deploy.py up
```

The bootstrap and smoke tools report actual blockers. A blocked smoke is not a pass. `deploy.py build/up` refuses any enabled tool that lacks validated smoke evidence, an approved license, or a sandboxed worker service. Do not bypass that guard by manually changing registry statuses; use `scripts/promote.py`.

## Compare existing outputs

Connect with a local token, select **Compare existing outputs**, and tick the tools that produced your files. Attach one result file per selected tool and optionally enter each tool version. Select **Compare uploaded outputs** to see the distinct candidates, reporting methods and source evidence. Expand the observations to inspect negative calls and score-only rows. **Download full report (JSON)** includes the complete comparison and file provenance. Imports are processed within the request and discarded after the response.

| Tool | Native file |
| --- | --- |
| EpiDope | Tab-separated `predicted_epitopes.csv` with reported intervals and scores |
| BepiPred 3 | `raw_output.csv` with both scores and row positions within each accession |
| DiscoTope 3 | Per-structure score CSV with the native call when present and tool-relative coordinates |
| GraphBepi | Final CSV containing the residue, score and native call. Enter a target identifier for the chain file. |
| ScanNet | Final CSV containing the model, chain, residue index, sequence and probability. Enter the target identifier. |

For other tabular outputs, or an alternate layout from one of these tools, use CSV or TSV and map the source headers. Supply a target identifier and either a start position or an explicit same-chain residue set. End positions are inclusive. A missing call stays unspecified unless you confirm that every row in the file represents a reported candidate. For author numbering, supply the chain, model and coordinate basis, including insertion codes where applicable. Discontinuous sets list individual members, for example `2;7;15` or `12^A;17;23`.

Use matching target identifiers and coordinate systems across files. For example, an EpiDope reported interval and a mapped candidate interval can agree when their target and exact span match. A score-only residue table contributes observations. The list shows agreement among distinct reporting tools and preserves each original score scale. The import limit is 10 MiB, 10,000 data rows and 20,000 explicit set members across the selected files.

## Local prediction jobs

Connect with a local token, upload one `.fa`, `.faa`, `.fasta`, or `.pdb`, then review the server-validated preview. PDB requires explicit antigen-chain selection and declared provenance; no chain is silently assumed to be antigen. Sequence methods can use the mapped chain sequence. The UI conservatively disables structure methods while origin is unknown. Compatible ready core methods default on; optional methods default off. Unavailable tools show actual registry blockers.

Jobs poll every three seconds. Cancellation, rerunning the same request, per-target failure reasons and registry hashes remain visible. Exact candidate matches are the default; shared residue coverage is a separate derived-overlap view. Both primary tables contain exactly **Epitope Candidate** and **Software Matching the Candidate**. Support is not probability. A successful empty result is distinct from zero successful predictors. Detailed JSON and residue TSV preserve provenance; CSV/TSV downloads export the whole selected view, not browser display filters.

## Choosing decisions per experiment

Scientific decisions the tools leave open are **fields you set per job**, not hard-coded values. Expand a method in the UI to see its parameters; they are validated, passed to the tool and stored in each result's `parameter_snapshot`. Where a source publishes a rule the field is pre-filled (BepiPred 3 `threshold` 0.1512, EpiDope `threshold` 0.818 and `residue_operator`, DiscoTope 3 `calibrated_score_epi_threshold` 0.90 and `candidate_policy`, GraphBepi 0.1763). Where none exists (SEMA-1D/3D, ScanNet, BepiPred 2, the IEDB scales, ABCpred) the field is **required** and the job is rejected until you choose a value.

## Enabling a predictor on your server

No predictor is enabled by default. Each is a separate sandboxed worker service (`compose.predictors.yaml`); only BepiPred 3 has one so far. Verify the sandbox on the server first: `docker compose -f compose.yaml -f compose.predictors.yaml run --rm worker-bepipred3 python -m app.jobs.sandbox selftest`. Then run `scripts/smoke.py` and promote with `scripts/promote.py` (requires passing evidence and your explicit license approval). `deploy.py` refuses enabled tools that lack evidence or a worker service. Open work and how to fix it: [issues_to_fix.md](issues_to_fix.md).

## Verification and commands

| Command | Purpose |
| --- | --- |
| `make doctor` | Docker/Compose, measured capacity and readiness blockers |
| `make bootstrap` | Lawful artifact acquisition/checksum workflow |
| `make build` | Build platform images; fail closed on unavailable worker bridge |
| `make up` | Start migrations and healthy platform services |
| `make smoke` | Real offline tool qualification; blockers do not pass |
| `make test` | Python tests and containerized UI tests/typecheck/build |
| `make status` | Per-predictor evidence and blockers |
| `make down` | Stop containers, preserve named data volumes |

`make test` builds an isolated Python 3.11 verifier image and a Node 24 verifier image, then runs both offline; no host scientific packages are required. Database integration tests require explicit disposable DB configuration and otherwise skip; inspect skips. Unit fixtures and browser API mocks do not fulfill real-inference E2E acceptance.

```sh
docker compose -f compose.yaml -f compose.gpu.yaml config --quiet
docker compose -f compose.yaml -f compose.legacy.yaml config --quiet
```

GPU/legacy overlays deliberately contain no runnable placeholder services. Qualification must supply real images, approved assets, NVIDIA Container Toolkit/device evidence where needed, fixed queues and one GPU-heavy task per device. No Docker socket is mounted. Current API and orchestrator share the job volume as trusted services; predictors must never receive that whole volume.

## Capacity, retention and backups

The inspected Docker Desktop engine has 8 CPUs and 7.47 GiB RAM; the platform is capped to a small fraction of heavyweight inference planning needs. The 32-64 GiB RAM / 100-200 GiB SSD recommendation is an estimate, not measured predictor capacity. Do not automatically raise Docker Desktop limits or start all ML builds concurrently.

Database, broker and jobs use named volumes and survive `down`; never use `down -v` unless intentional deletion is authorized. Model licenses and private artifacts stay under ignored paths, never public images. Default backend quotas are four active jobs and 1 GiB uploaded bytes per owner; these do **not** impose a total raw-output disk quota. Automatic retention defaults to 30 days and runs through committed, retry-safe cleanup; set `PRED_EPI_RETENTION_DAYS=0` in the orchestrator environment to opt out. Started attempts without trustworthy process-stop proof are deliberately retained even after expiry, so complete reclamation remains blocked. Monitor disk usage; do not delete active or uncertain attempt directories manually. See [cleanup](docs/cleanup.md) and [final verification](docs/verification.md). Raw-output quota enforcement remains a release blocker.

For consistent backups, stop submission/API/orchestrator, dump PostgreSQL with `pg_dump --format=custom`, snapshot the jobs volume plus registry/model manifests at the same checkpoint, and encrypt backups with access controls equivalent to source data. Back up credentials separately. Restore into an isolated deployment, restore both DB and matching artifacts, verify hashes, and only then resume orchestration. Backup/restore rehearsal is still required; a DB-only backup cannot reconstruct raw evidence. Avoid PowerShell text redirection for binary dumps; stream bytes with a binary-safe tool.
