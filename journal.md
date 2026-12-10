# Project journal and agent handoff

Last updated: 2026-12-07. This file describes the delivered code and observed
results, not a claim that the original specification is complete. Recheck live
state before acting: containers, local artifacts, credentials and capacities can
change between sessions.

## 1. Read this first

**The application runs, but no prediction method is qualified or enabled.**
Uploads and previews work; prediction submission is intentionally unavailable.
There are 20 registry entries, not 20 installed working predictors. Do not resolve
this by changing `enabled` or `status` flags without genuine evidence.

The most recent completed work was upload/UI clarification, tested and deployed.
A later effort to make prediction operational was planned but halted; it did not
deliver a successful predictor or a production sandbox. No successful prediction
on the user's local dataset has been reported. Local upload validation must not
be confused with inference.

Start with these documents:

- `README.md`: platform startup, authentication and developer commands.
- `docs/verification.md`: independent verification results and review findings.
- `docs/release-gates.md`: unresolved engineering and operational gates.
- `docs/tool-status.md`: initial source audit plus subsequent runtime observations.
- `docs/iedb-acquisition.md`: explicit user decision and acquisition constraints.
- `docs/security-acceptance.md`: isolation requirements and actual probes.

## 2. Original objective and constraints

The requested product is a private, noncommercial academic, local-first Linux
x86-64 application using Docker/Compose, with optional NVIDIA GPU support. It
accepts one FASTA or PDB file per job, routes compatible enabled methods, retains
raw evidence, and returns exactly two primary columns:

1. `Epitope Candidate`
2. `Software Matching the Candidate`

Exact candidate equality is the default view. Shared residue coverage is a
separate derived-overlap view. Different chains, models, positions and candidate
kinds must retain distinct identities even if peptide strings match. Never turn
a discontinuous residue set into its bounding interval, average incompatible
model scores, or interpret method agreement as calibrated confidence.

User constraints that remain in force:

- No external prediction submissions or automatic structure prediction.
- No paid-tool dependency for the core platform.
- Use lawful distributions; no license-gate bypass or invented model assets.
- Keep exact algorithm versions separate; do not silently replace historical tools.
- A method becomes ready only after actual local offline inference and mapping
  checks pass; mocks and parser tests do not establish readiness.
- Preserve raw outputs, configuration, hashes, failures and evaluation masks.
- No Docker socket in API/workers, no user-controlled executable/image/path, and
  no runtime model downloads in response to uploads.
- The user selected "Keep IEDB blocked" on 2026-12-07 and **removed that block on
  2026-12-10**. Operator policy no longer bars IEDB acquisition; license review,
  authorized artifacts and every readiness gate continue to apply unchanged.
- The user now requested a repository commit/push and this comprehensive handoff.
  That does not authorize publishing credentials, weights or uploaded data.

## 3. Starting point and environment

The repository originally contained only `README.md` and a Python `.gitignore`
on branch `main`, with initial commit `d33b2a6`. Remote configuration observed:
`origin = git@github.com:paulocilasjr/pred_epi.git`.

Development occurred on Windows PowerShell at
`C:\Users\4475918\project\pred_epi`, using Docker Desktop Linux x86-64 containers.
Observed Docker allocation was 8 CPUs and 8,015,708,160 bytes RAM (about 7.5 GiB).
GPU execution was not verified. This is not a fresh native Linux deployment test.
Host Python was 3.11; frontend builds use a pinned Node 24 container rather than
the older host Node installation. PowerShell uses `;`, not Bash-style `&&`.

At the last completed UI deployment, the platform was healthy at
`http://127.0.0.1:8080`, with `ready_tools: 0`. Check again rather than assuming
the process remains running. No host memory settings were changed.

## 4. Implemented platform

### Frontend and local authentication

`frontend/` contains React, TypeScript and Vite with locked npm dependencies.
The interface implements local-token login, file picker/drop, target previews,
explicit antigen-chain selection, structure origin, registry-driven method
selection, job polling/cancel/rerun controls, separate exact/coverage views,
two-column tables, filtering and downloads.

The token is a local application credential, not a Snowflake or prediction-service
credential. `scripts/configure.py` creates ignored `.env` with per-owner tokens.
Tokens stay in browser memory; reload requires reconnecting. Do not print tokens
in logs, put them in URLs, or commit `.env`.

Latest UI fixes in `frontend/src/App.tsx` and `components/UploadPicker.tsx`:

- Disabled upload controls explain whether login, a pending request, or a running
  job prevents selection/drop.
- Status distinguishes local selection, upload/validation in progress, validated
  input, and failed upload. A filename alone is not presented as validation proof.
- Upload errors appear next to the picker and are accessible via descriptions.
- Switching or clearing accounts resets stale filename/error state.
- Zero qualified predictors is explained separately from successful upload.
- Later-page report evidence uses page-local indexing; missing evidence is rejected.

### API, database and orchestration

`backend/` contains FastAPI/Pydantic, SQLAlchemy/PostgreSQL, Alembic migrations,
Celery/Redis, authenticated ownership checks and a transactional dispatch outbox.
Routes cover tools, upload, submit/status/results/downloads/artifacts, cancel,
delete, and health endpoints. Large evidence stays on disk; database records
hold state, references, hashes and normalized metadata.

Task handling includes fixed dispatch names, per-method queues, attempt fencing,
leases/heartbeats, bounded retries, reconciliation, partial success and validated
result commits. These mechanisms were tested with synthetic subprocesses against
real services. They are not proof of a working production prediction pipeline.

Important code:

- `backend/app/api/routes.py`, `limits.py`, `reports.py`.
- `backend/app/jobs/service.py`, `dispatcher.py`, `worker.py`, `artifacts.py`.
- `backend/app/db/models.py` and `backend/migrations/versions/`.

### Coordinate contracts and consensus

`backend/app/normalization/` implements bounded FASTA/PDB parsing, structural
residue identity, conservative segment boundaries, alternate-location handling,
and explicit tool-coordinate translations. Unsupported/ambiguous inputs are
rejected rather than silently repaired. Original input bytes remain unchanged.

`parse_upload` assigns stable target IDs from the exact input SHA-256 and target
index. The same bytes yield repeatable identities; altered headers/whitespace
change the digest. These IDs are not authorization secrets. Full FASTA headers
are preserved; normalized duplicate headers are rejected. Lowercase amino-acid
conversion is disclosed with a warning.

`backend/app/schemas.py` and `contracts/` define strict target/result contracts.
Semantic checks reject invalid coordinates, conflicting calls, unknown targets,
nonfinite values and unsupported segment-spanning linear candidates. Missing
evaluation is distinct from a negative call. Result provenance is checked against
the frozen task configuration, including pinned source revision on residue calls.

`backend/app/consensus/` groups exact target/kind/residue-set identities, deduplicates
methods, computes separately labeled shared coverage and discontinuous overlap
evidence, and exports spreadsheet-safe CSV/TSV plus audit JSON/residue TSV.
`scripts/replay_report.py` replays retained normalized evidence without inference.

### Deployment, retention and hardening

Base `compose.yaml` runs frontend/proxy, API, PostgreSQL, Redis, migration and
orchestrator services. Only frontend loopback port 8080 is published. Backend
services use an internal network; frontend has an edge network for host access.
Do not claim every service has no egress. No Docker socket is mounted.

Container definitions include nonroot identities, read-only roots, dropped
capabilities and resource limits. Proxy hardening includes security headers,
bounded requests and fixed upstream routing. GPU/legacy overlays currently
describe disabled policy, not qualified runnable worker services.

Deletion was fixed to commit a database cleanup intent before removing files.
GC is retryable and uses race-resistant POSIX path handling. Retention defaults
to 30 days, runs periodically through the orchestrator, and accepts an explicit
orchestrator-environment opt-out. **Started attempts currently remain protected
from deletion because trustworthy process-stop proof is not integrated.**
Uploaded-byte quota is not a total output/cache disk quota. Backup/restore is
documented but not rehearsed.

## 5. Predictor registry and actual implementation status

| Methods | What exists | Why not ready |
| --- | --- | --- |
| BepiPred3 | Inspected pinned source, acquired private assets, adapter, invocation wrapper, built image and actual failed offline attempts | Checkpoint allocation failure; production isolation/integration unqualified |
| DiscoTope3 | Inspected source, local adapter, Dockerfile and 19 offline parser tests | Runtime/model qualification incomplete; adapter returns residue calls without integrated candidate generation |
| EpiDope | Inspected source, native-output parser, legacy JSON sidecar, image metadata, 37 parser/source-writer tests | External model terms/assets and runtime parity incomplete; native/residue boundary semantics not integrated with shared validation |
| BepiPred2 | Registry entry and acquisition guidance | Exact authorized 2.0c archive/rights not supplied |
| Kolaskar, Emini, Parker, Chou-Fasman, Karplus-Schulz, ElliPro | Official acquisition metadata and registry blockers | Operator block removed 2026-12-10; license review and authorized packages outstanding, no package/license acceptance performed |
| SEMA-1D / SEMA-3D | Source audit, distinct registry modes in one family | Model/runtime integration and documented binary decision policy unverified |
| ScanNet epitope mode | Source audit and registry blocker | Complete runtime/checkpoint qualification and binary decision policy unverified |
| GraphBepi | Source/checkpoint-location audit and registry blocker | Intended-use permissions unresolved; runtime unqualified |
| ABCpred, BcePred, iBCE-EL, DiscoTope2, SEPPA3 | Historical acquisition investigation and explicit blockers | Exact local engines, permissions or usable complete artifacts remain unverified |
| Jameson-Wolf / Protean 3D | Commercial exclusion entry | No paid license assumed or verified headless integration |

The actual method adapters are BepiPred3, DiscoTope3 and EpiDope. Most remaining
`workers/<method>/` directories contain blocker READMEs, not functioning runtimes.
Physicochemical scales are labeled separately from calibrated predictors.

The six source commits resolved during the audit are in `locks/upstream-pins.json`:

- BepiPred3: `98bedf2471e04766c981585180c20da7961c6804`.
- EpiDope: `820e4bc90e533d6ab656f33375aa34eb81ccca8b`.
- SEMA: `a153165133062ec17740f12c67ad172b06693a81`.
- DiscoTope3: `35d9f2e55f97eaba2a7acefbc394db58fb9670bc`.
- ScanNet: `a61623cd98d243c2ff4cd03fc3619d2d22ec50e7`.
- GraphBepi: `a790e4d3fc1ebc1647423e3fa77a2d64fd23679d`.

These are source pins, not proof of a usable image or complete model lock.

## 6. Where execution stopped

### Observed model failure

The real BepiPred3 fixture attempt ran with networking disabled. The first failure
concerned checkpoint metadata loading. A subsequent run progressed further but
failed in checkpoint storage allocation with `OSError: [Errno 12] Cannot allocate
memory`. Recorded elapsed time was 638.84 seconds, peak cgroup memory
1,628,360,704 bytes, exit 1, `OOMKilled=false`, with a 5 GiB container cap.
These observations do not prove that the cap was exhausted or that the model
file is corrupt. No successful repeated inference exists.

Private logs/manifests were retained at
`vendor/bepipred3/offline-smoke-2/`, including run output and container inspection.
They are not in Git and may be absent on another machine. See the worker README
for the recorded history, rather than treating old source-audit statements about
unacquired artifacts as current inventory.

### Production execution boundary

`backend/app/jobs/worker.py` deliberately uses a disabled native launcher. A
Celery lifecycle bridge exists, but no production child boundary has demonstrated
per-attempt filesystem, network and complete process-tree containment. Simply
mounting all jobs read-write and validating path strings does not satisfy this.

Recorded probes found namespace creation denied under the tested container
settings, bubblewrap absent, and Landlock ABI 7 available. Availability is not an
implemented or tested policy. The base Compose file has no production predictor
consumer service, and `scripts/deploy.py` refuses enabled tools without integration.

### Later requests and scope changes

The user asked to make predictors operational and approved a plan. That effort
was stopped before a new inference result or runtime activation. Discussion
included contradictory blanket statements about package installation; those
statements are not authoritative license findings, executable specifications,
or evidence of completed work. A future agent must independently assess the
requested scope, applicable safety requirements and actual permissions. This
journal is a factual handoff, not authorization to bypass safeguards.

After the stop, the user selected general upload/UI fixes. Those fixes were
completed using synthetic inputs without installing or enabling predictors.
The latest subsequent request is to document, commit and push existing work.

## 7. Verification evidence and caveats

These are separate, overlapping runs. Do not add the counts as a unique total.
Earlier counts describe earlier snapshots; the entire suite has not been rerun
solely for this documentation/commit request.

| Check | Recorded outcome | Scope |
| --- | --- | --- |
| Source/registry audit | 9 passed | Source pins, provenance and disabled readiness consistency |
| Independent offline Python verifier | 205 passed, 9 subtests, 58 skipped | Skips explicitly reviewed; not real predictor readiness |
| PostgreSQL/Redis tests | 56 passed | 18 security checks plus 38 backend/cleanup/bridge checks; synthetic subprocesses |
| Lead unit snapshot | 136 passed, 9 subtests | Before two additional smoke CLI regression tests |
| Predictor parser/supervision suite | 71 passed | One Windows path assertion corrected; no model inference |
| Smoke CLI dependency tests | 2 passed | No-runtime/help paths work without backend site packages |
| UI before recent UX changes | 22 passed | Includes two later-page evidence regression tests |
| UI after zero-ready explanation | 23 passed | Upload and unavailable predictor states separated |
| Latest UI suite | 26 passed | Disabled reasons, upload error/state and account reset regressions |
| Frontend TypeScript/build | Passed after latest UI changes | Latest observed image `sha256:99b2f91bff4fc7d85dc9ebba56c5382780ea5e42fea33b5be309e010fde91a0b` |
| Browser workflows | 3 passed in independent verification | Actual authenticated upload/preview API with synthetic FASTA/PDB, not inference |
| Proxy security | 9 passed on repeat | An earlier transient 502 was disclosed, not hidden |
| Latest live UI check | Passed | Logged-out explanation, synthetic upload validated state and clear-account reset |
| Real BepiPred3 inference | Failed | No successful scientific E2E or repeatability result |

An early live check also uploaded the user's local FASTA and confirmed one
352-residue record with no validation warnings. It did not execute prediction.
The user dataset is excluded from this source commit; do not assume it exists in
a fresh clone. Synthetic fixtures suffice for generic platform regression tests.

The initial independent verifier completed test runs but did not finalize its
handoff. A replacement reviewer inspected the pagination fix, reran the then-22
UI tests and consolidated `docs/verification.md`. That document clearly attributes
prior results rather than claiming all suites were rerun during recovery.

## 8. Start and inspect the platform

Use an authorized local environment with Docker Engine/Compose and Python 3.11.
On Windows, start Docker Desktop with Linux containers. From the repository root:

```powershell
python scripts/configure.py
python scripts/doctor.py
python scripts/deploy.py build
python scripts/deploy.py up
python scripts/status.py
```

Open `http://127.0.0.1:8080`. Read the local token from ignored `.env` yourself;
never send it to chat or commit it. Enter it and click Connect. Both upload
controls remain disabled until authentication succeeds. Reload clears login.
An upload can succeed even when every predictor remains disabled.

```powershell
Invoke-RestMethod 'http://127.0.0.1:8080/health/ready'
docker compose logs --tail 100 api frontend orchestrator
python scripts/deploy.py test
python scripts/smoke.py
python scripts/deploy.py down
```

`smoke.py` without a qualifying runtime intentionally returns nonzero and an
explicit failed-gate message. It does not install models or prove readiness.
`bootstrap.py` defaults to checking existing acquired sources: a fresh clone
without private artifacts may report missing sources. It is not an automatic
installer for all methods. Use documented help and permission review before
artifact acquisition. Do not infer fresh-clone full readiness from these commands.

`deploy.py test` runs isolated Docker test images; some database/browser/vendor
tests need explicit fixtures and otherwise skip. Review the fixture source and
database names before enabling integration tests: they truncate disposable tables
and may flush a disposable Redis database. Never use production data for them.

`down` preserves named volumes. Do not use `down -v`, prune unrelated Docker
resources, reset Git, or overwrite `.env` without authorization.

## 9. Private assets and what a clone does not contain

Do not commit `.env`, tokens, user uploads, generated job data, model weights,
licensed archives, certificates or virtual environments. Git ignores cover the
main private paths. This handoff intentionally excludes `test_data/` and local
`.cortex/` session artifacts from the source snapshot. Nothing about their
exclusion means those files were deleted from the developer's computer.

`vendor/` may contain acquired source trees, checkpoints, wheel caches, trusted
public CA bundles and failed-smoke evidence. Local Docker images/volumes and the
development `.venv` are also machine-specific. Verify their presence, provenance
and hashes instead of assuming they were pushed. `locks/upstream-audit.json`
contains captured public-source evidence, not a model archive or executable
runtime installation.

The host's corporate TLS trust caused dependency-download failures. No TLS
verification bypass is authorized. Existing trust-export helpers concern local
public root certificates; do not publish the machine's trust inventory needlessly.

## 10. Remaining acceptance checklist

This is a list of unmet gates, not a claim all work can proceed without further
review or authorization. Do not restart the entire audit if a narrower current
check resolves the relevant question.

1. Recheck repository state, readiness registry, actual local artifacts and
   operator permissions. The IEDB operator block was removed on 2026-12-10;
   acquisition still needs license review and explicit per-fetch authorization.
2. Complete and independently verify the production execution boundary. Generic
   containment tests must cover sibling files, input/model mutation, all network
   routes, timeout/cancellation, lost leases, descendants and supervisor failure.
3. Integrate trustworthy process-stop evidence with cleanup. A terminal state or
   expired lease is not stop proof. Started work must remain protected otherwise.
4. Establish real, lawful runtime qualification before any activation: complete
   artifacts, documented semantics, tested devices/lengths, offline execution,
   immutable provenance and repeatability. A registry toggle is not a repair.
5. Resolve outstanding adapter semantics before those methods enter production.
   EpiDope native regions and residue calls differ at equality; shared validation
   must preserve the distinction. DiscoTope currently emits calls, not integrated
   candidates; never invent discontinuous clusters from them.
6. Make readiness promotion evidence-backed and compatible with current audit
   checks. Some initial source-audit tests intentionally assume disabled methods;
   do not weaken them just to obtain a green result. Separate historical audit
   assertions from demonstrated runtime qualification.
7. Finish full application integration and live worker availability reporting,
   followed by genuine successful job, empty-success, partial-failure, cancellation
   and export E2E acceptance. Synthetic production outputs are forbidden.
8. Complete output/cache quotas, backup/restore rehearsal, restart persistence,
   native Linux qualification and optional GPU scheduling/device tests.
9. Update `docs/tool-status.md`, `docs/verification.md`, registry metadata and this
   journal from actual evidence. Preserve unresolved blockers individually.

## 11. How the next agent should work

- Read the current code before proposing a fix; protect unrelated user edits.
- Use small ownership boundaries if delegating, and obtain actual completion
  evidence. Avoid repeated broad audits, uncontrolled parallel ML workloads and
  repeated status polling. Send concise progress/blocker handoffs.
- Use benign synthetic fixtures for generic software tests. Keep platform test
  success distinct from biological inference or model validation.
- Never claim successful installation, inference, permission, device support or
  threshold semantics that were not verified.
- Leave incomplete release gates explicit. The user's request to commit this
  snapshot is not acceptance of a completed scientific product.
- The present source-control request authorizes this commit and push only; future
  commits, destructive operations, purchases and external communications require
  their own applicable authorization.
