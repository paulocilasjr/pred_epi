# Issues to fix

What is still open after the engineering pass of 2026-12-10, with the fix for each. Nothing
here is marked ready: **all 20 methods remain `enabled=false`** until `scripts/promote.py` is run
from passing smoke evidence.

Legend: **[Verify]** code exists but could not be executed from the Windows dev host. **[You]** needs
a human decision, permission or purchase. **[Build]** engineering that needs an artifact you do not
have yet.

## What changed (for context)

- Open scientific decisions are now **user-selected parameters** declared in `registry/tools.yaml`
  (`parameter_definitions`, optionally `required`). They are validated at submit time, shown in the UI,
  re-validated in the worker (`workers/runner.py`) and recorded in each result's `parameter_snapshot`.
  Source defaults are kept where the source states one (BepiPred3 0.1512, EpiDope 0.818, DiscoTope3 0.90,
  GraphBepi 0.1763, Emini 1.0). Where no rule exists (SEMA-1D/3D, ScanNet, BepiPred2, four IEDB scales,
  ABCpred) the user **must** choose, and a job without it is rejected with a clear message.
- Per-attempt sandbox, worker service, stop proof, output-size watchdog, evidence-based promotion,
  a real `deploy.py` gate, backup/restore, and the EpiDope boundary validator rule were implemented.

---

## A. Must be verified on the Linux server before first use  [Verify]

| # | Problem | How to fix / verify |
| --- | --- | --- |
| A1 | The sandbox (`backend/app/jobs/sandbox.py`: Landlock fs+TCP, seccomp, no_new_privs) is unexercised on a real kernel. The seccomp program is unit-tested with a reference BPF interpreter and the syscall numbers are tabulated for x86_64/aarch64, but Landlock/seccomp calls were never run. | On the server: `docker compose -f compose.yaml -f compose.predictors.yaml run --rm worker-bepipred3 python -m app.jobs.sandbox selftest`. It forks, confines the child and actively tries socket/UDP/TCP, write and read outside the attempt dir, traversal, ptrace and mount. It must print `"passed": true` with `escaped: []`. Treat any other result as a release blocker. Needs Linux >= 6.7 (Landlock ABI 4 for TCP). |
| A2 | Docker's default seccomp profile may block `landlock_*` syscalls on older engines, so `available()` would report Landlock missing and no predictor would launch (fail-closed, by design). | Upgrade Docker Engine/containerd to a release whose default profile allows landlock, or supply a custom seccomp profile that adds `landlock_create_ruleset`, `landlock_add_rule`, `landlock_restrict_self` via `security_opt: [seccomp=<file>]`. Do **not** use `seccomp=unconfined`. Re-run A1. |
| A3 | `workers/bepipred3/Dockerfile.service` (predictor + control plane in one image) was never built. The predictor image resolves on Python 3.10 while `backend/pyproject.toml` declares `>=3.11`; the build runs `pip check` and an import test so a conflict fails loudly. | Build predictor image, set `PRED_EPI_BEPIPRED3_IMAGE=sha256:...` and `PRED_EPI_MODELS_DIR` in `.env`, then `docker compose -f compose.yaml -f compose.predictors.yaml build worker-bepipred3`. If the 3.10/3.11 mismatch bites, either relax `requires-python` to `>=3.10` after testing the control plane on 3.10, or rebuild the predictor on 3.11 after re-resolving its wheels (`workers/resolve_dependencies.py`). |
| A4 | DB-backed tests (`tests/integration/test_backend.py`, `test_worker_bridge.py`, `test_cleanup.py`) skip here, so migration `0003_process_stop_proof`, `mark_process_stopped` and the output watchdog are untested against PostgreSQL/Redis. | `python scripts/deploy.py test` with the disposable-DB configuration described in `docs/verification.md`; inspect skips, a skip is not a pass. Add an integration test that launches a synthetic child that double-forks and assert `process_stopped_at` is set only after the orphan is reaped. |
| A5 | `scripts/backup.py` (pg_dump custom format + jobs-volume tar + SHA-256 manifest) was not run; only its integrity check was exercised. | Run a full backup, restore into an **isolated** stack, verify artifact hashes, and record the rehearsal in `docs/verification.md`. |
| A6 | `compose.predictors.yaml` is syntax-unchecked here (no Docker). | `docker compose -f compose.yaml -f compose.predictors.yaml config --quiet` on the server. |

## B. Engineering that needs the server or an artifact  [Build]

| # | Problem | How to fix |
| --- | --- | --- |
| B1 | **BepiPred3 allocation failure** (`OSError: [Errno 12]` while loading checkpoints, peak 1.63 GB vs 5 GiB cap, `OOMKilled=false`) is undiagnosed. It was observed on a ~7.5 GiB Docker Desktop VM running other containers. | Reproduce on the quiet Linux server with `PRED_EPI_BEPIPRED3_MEMORY=12g`. Check `vm.overcommit_memory`, `vm.max_map_count`, `ulimit -v`, and whether the 2.6 GB ESM-2 checkpoint is being memory-mapped. If it recurs, try `torch.load(..., mmap=False)` in `workers/bepipred3/invoke.py`, or pre-convert the checkpoint. Then run `scripts/smoke.py` twice. Never mark ready without the repeat-identity evidence. |
| B2 | Only **BepiPred3** has a worker service. DiscoTope3 and EpiDope have adapters and now honour user parameters, but no service image/entry in `compose.predictors.yaml`, and `fixed_runner_arguments` / `runner.gate()` dispatch only `bepipred3`. | For each: add `workers/<tool>/Dockerfile.service` (copy the BepiPred3 pattern), a `worker-<tool>` service, a branch in `runner.gate()` + `execute()`, and a queue name equal to the method id. DiscoTope3 needs ESM-IF1 (B3) and the dependency lock (`xgboost-cpu`). EpiDope's runtime is Python 3.6/TensorFlow 1.13: keep `workers/epidope/invoke.py` as a legacy-Python child launched by the 3.x runner, inside the same sandbox. |
| B3 | DiscoTope3 needs the external ESM-IF1 checkpoint fetched, hashed and mounted at `/models/torch/hub/checkpoints/`, plus extraction and hashing of the 100 XGBoost files. | After the checkpoint terms are cleared (C3): add a bootstrap script analogous to `workers/acquire_esm2.py`, hash-lock into `/models/runtime.json`, verify trusted checkpoint loading under torch 2.10 with a narrow `add_safe_globals` allowlist (as done for `argparse.Namespace` in BP3), run the offline smoke. |
| B4 | EpiDope: the 11 Git LFS model files are pointers, not tensors; the ELMo tensor is 374 MB. | Fetch real LFS objects through the official repository, verify the recorded SHA-256s (`vendor/epidope/acquisition.json`), then confirm the `flomock/epidope@sha256:e16bf5aa...` image matches the pinned source before using the scaffold Dockerfile. |
| B5 | No adapters/runtimes for **SEMA-1D/3D, ScanNet, GraphBepi, BepiPred 2.0c, ElliPro, the IEDB scales, ABCpred, BcePred**. Their *parameters* are declared, but there is nothing to run. | Each needs its artifacts first (section C), then: inspect the real entrypoint and output, write `workers/<tool>/adapter.py` + `invoke.py` following BepiPred3, add unit tests with a synthetic output in the true native format, a Dockerfile, a worker service, and a smoke fixture. SEMA: five ESM2-3B (1D) / SaProt (3D) checkpoints and notebook-to-script porting. ScanNet: isolate Python 3.6.12 / legacy TensorFlow. GraphBepi: DSSP 2.0.4 and a GPU runtime. ElliPro: Java + local-PDB mode only, map discontinuous clusters to `native_cluster`. |
| B6 | **GPU methods** (GraphBepi, possibly SEMA/DiscoTope on GPU) have no scheduling or device-test path; `compose.gpu.yaml` is empty. | Install NVIDIA Container Toolkit, add `deploy.resources.reservations.devices` for the worker, keep `--concurrency 1` per device, add a device smoke and record `supported_devices` from evidence, not assumption. |
| B7 | **Per-owner total disk quota.** Each attempt is capped (output watchdog kills a predictor exceeding `max_stored_bytes`, RLIMIT_FSIZE caps single files) but nothing bounds *all* retained output for an owner or the shared volume. | Add an `owner_output_bytes` accumulator updated in `finish_attempt`, reject submission above a configured owner cap, and alert on volume use. Needs a DB migration and tests against PostgreSQL. |
| B8 | **Stop proof after a worker crash.** `process_stopped_at` is recorded only when the worker itself reaps its descendants. If the whole container dies, started attempts stay un-proven and are retained (safe, but never reclaimed). | On worker start, a fresh container PID namespace proves any earlier attempt of that worker host is dead: record a `worker_id` on the attempt and mark attempts of a previous `worker_id` stopped at boot. Needs the schema column and a boot hook (`celery worker_ready`). |
| B9 | The sandbox confines the child, but the **control plane in the same container still holds the DB and broker credentials** and mounts the whole jobs volume (child env is scrubbed and Landlock-confined to one attempt dir). | Acceptable only after A1 passes. For a stronger boundary, run the control plane in a separate container and execute predictors in a gVisor/Kata/Firecracker runtime, or give each predictor its own job-scoped volume. |
| B10 | Native-interval validation accepts a negative residue call only when its score equals `native_boundary_score` (EpiDope `>=`). Other native-vs-call mismatches are still rejected. | If a future tool needs a different native rule, add it explicitly with its own boundary semantics and tests; do not widen the rule. |
| B11 | Registry changes require re-pinning `registry_canonical_json_sha256` in `locks/upstream-pins.json`. `scripts/promote.py` does it, but manual registry edits do not. | Add a `scripts/repin_registry.py` and call it from CI, or document that every manual edit is followed by the audit test and a reviewed pin update. |

## C. Decisions, permissions and artifacts only you can supply  [You]

| Method | Problem | How to fix |
| --- | --- | --- |
| IEDB: Kolaskar, Emini, Parker, Chou-Fasman, Karplus-Schulz, ElliPro | The block you set was removed, but downloads still imply acceptance of Non-Profit OSL 3.0 plus DTU/NetMHC terms whose scope per component is unclear. No package was acquired. | Have your institution review the two licenses and ask `license@iedb.org` which terms apply to the exact versions in `docs/iedb-acquisition.md`; then authorize the download explicitly (the assistant will not click "Agree and Download"), hash the archive, and proceed with B5. |
| BepiPred 2.0c | Needs the DTU-authorized archive. | Request it via the DTU form, confirm private deployment/benchmark rights, supply the archive with its SHA-256 under `vendor/`. |
| GraphBepi | Repository has no LICENSE; checkpoint present without a permission grant. | Obtain written permission from the authors for code and checkpoint; audit DSSP and ESM terms. |
| DiscoTope3, EpiDope, SEMA, ScanNet checkpoints | Model/weight terms are unreviewed (ESM-IF1, ELMo, ESM2-3B/SaProt, PAI_noMSA). | Review each model's terms for your intended use; record the approval in the registry via `scripts/promote.py --approve-license`. |
| BepiPred3 | Root README is academic/noncommercial; nested pip MIT does not override it. Local qualification review is recorded, redistribution is not cleared. | Confirm your use is noncommercial or obtain the for-profit license; never publish the image. |
| ABCpred, BcePred | Packages sit behind OSDDlinux registration; never downloaded. | Email `raghava@iiitd.ac.in` (versions, hashes, terms, containerization), complete registration yourself, inspect without installing or running maintainer scripts. |
| iBCE-EL | Only a web server and datasets exist; no standalone engine. | Ask the authors for a local engine, trained ensemble, license and threshold. If none exists the method cannot be offered; do not fall back to the web service. |
| DiscoTope 2.0 | DTU no longer lists a 2.0 offline release. | Request the exact 2.0 distribution; do not substitute 1.1a or 3.0. |
| SEPPA 3.0 | Only a web server/result files are published; hosts did not respond. | Contact Zhiwei Cao or Tianyi Qiu for an offline engine and rights. |
| Jameson-Wolf | Paid DNASTAR product, no verified headless integration. | Stay excluded unless you hold a license and vendor-supported automation terms. |
| Threshold *defaults* | You can now choose per experiment, but the platform ships no default for SEMA, ScanNet, BepiPred2 or the IEDB scales on purpose. | Optionally record a lab-wide default in `default_parameters` once your PI approves a documented rationale; otherwise leave it required. |
| Host | A native Linux host with >= 32 GiB RAM, 100 GiB SSD (more for GPU methods), quiet during qualification. Docker Desktop on Windows is not a qualified target. | Provision it, run section A, then qualify one tool at a time (serialize heavy builds). |

## D. Path to turning a predictor on

1. Section A passes on the server (sandbox selftest, worker image builds).
2. Artifacts acquired and hashed; licenses reviewed (section C).
3. `python scripts/smoke.py --request ... --image sha256:... --models ... --output <new dir>` passes twice offline.
4. `python scripts/promote.py --method <id> --evidence <dir>/smoke.json --license-reference <ref> --approve-license "<statement>"`.
5. Restart api/orchestrator, then `python scripts/deploy.py build && python scripts/deploy.py up`.
6. Real FASTA/PDB end-to-end, partial failure, cancellation and export checks; record in `docs/verification.md`.
