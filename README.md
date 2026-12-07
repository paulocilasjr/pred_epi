# Local epitope prediction platform

React/TypeScript UI, authenticated FastAPI API, immutable input coordinates, deterministic consensus, PostgreSQL migrations and Redis outbox orchestration for local B-cell epitope evidence.

**This is not yet an operational prediction suite.** The registry currently has no verified enabled predictor. Upload/preview and platform logic are usable; submission is disabled rather than generating substitute predictions. See [tool status](docs/tool-status.md), [architecture](docs/architecture.md), and [coordinate contract](docs/coordinate-contract.md). Synthetic tests verify software logic, not predictor accuracy or readiness.

## Start the platform

Prerequisites: Linux containers, Docker Compose, Python 3.11, and optional GNU Make. The UI build runs with pinned Node 24 in Docker; host Node 18 is not used. Native Linux qualification and GPU tests remain separate release gates.

```sh
python scripts/configure.py
make doctor
make bootstrap
make build
make up
```

`configure.py` creates an ignored `.env` without printing tokens. Read its `PRED_EPI_TOKENS` JSON locally and enter the `local` account's token in the UI. Do not paste credentials into issues or chat. Restrict Windows file ACLs to your account; POSIX mode 0600 alone does not enforce Windows ACLs. Separate users require distinct names and tokens in this JSON. Restart API/orchestrator after credential changes. Tokens remain in browser memory only and clear on reload.

Open **http://127.0.0.1:8080**. Only this loopback port is exposed; the API is behind the proxy. `GET /health/ready` checks DB/broker/registry and reports the ready-tool count separately. Do not publish this HTTP port or use it as a multi-user public deployment without TLS, identity lifecycle and an independent security review.

PowerShell without Make:

```powershell
python scripts/doctor.py
python scripts/bootstrap.py
python scripts/deploy.py build
python scripts/deploy.py up
python scripts/status.py
python scripts/smoke.py
python scripts/deploy.py test
python scripts/deploy.py down
```

The bootstrap and smoke tools report actual blockers. A blocked smoke is not a pass. `deploy.py build/up` refuses any enabled tool until an audited queue consumer and per-attempt filesystem isolation bridge are installed. Do not bypass that guard by manually changing registry statuses.

## Workflow

Connect with a local token, upload one `.fa`, `.faa`, `.fasta`, or `.pdb`, then review the server-validated preview. PDB requires explicit antigen-chain selection and declared provenance; no chain is silently assumed to be antigen. Sequence methods can use the mapped chain sequence. The UI conservatively disables structure methods while origin is unknown. Compatible ready core methods default on; optional methods default off. Unavailable tools show actual registry blockers.

Jobs poll every three seconds. Cancellation, rerunning the same request, per-target failure reasons and registry hashes remain visible. Exact candidate matches are the default; shared residue coverage is a separate derived-overlap view. Both primary tables contain exactly **Epitope Candidate** and **Software Matching the Candidate**. Support is not probability. A successful empty result is distinct from zero successful predictors. Detailed JSON and residue TSV preserve provenance; CSV/TSV downloads export the whole selected view, not browser display filters.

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
