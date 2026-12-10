# Release acceptance evidence

As of 2026-12-07: **full release acceptance is NOT met. Zero predictors are ready; all 20 methods remain disabled.** The implemented local platform supports authenticated uploads/previews and tested software infrastructure, not an operational prediction suite.

The final execution ledger and review findings are in [verification.md](verification.md). Per-method blockers remain authoritative in [tool-status.md](tool-status.md) and the registry. Synthetic tests never establish inference readiness.

## Gates

| Gate | Current evidence | Acceptance |
| --- | --- | --- |
| Provenance | 20-method registry; pinned source and acquisition audits; unresolved model/permission gates | Partial |
| Coordinates/contracts | Passing FASTA/PDB, immutable identities, malformed input and evidence tests | Component checks pass |
| Sequence inference | Real offline BepiPred3 checkpoint allocation failed; EpiDope has parser/source-writer tests only | Not met |
| Structure inference | DiscoTope3 parser tests preserve native flags/missing masks; no successful inference | Not met |
| Consensus/exports | Synthetic exact/coverage, identity, deduplication and export tests; UI page-local evidence regression fixed | Component checks pass; real-result E2E not met |
| Orchestration | 56 real PostgreSQL/Redis checks passed, including 18 new security checks and 38 existing checks | Trusted lifecycle tested; production predictor integration blocked |
| Browser | Three live authenticated upload/preview checks passed with synthetic FASTA/PDB; submission blocked at zero ready | Platform checks pass; real prediction/download workflow not met |
| Isolation | Backend egress denial measured; no Docker socket; native launcher fails closed | Per-attempt native filesystem/network/process-tree sandbox not met |
| Retention/deletion | Committed tombstones, retry-safe POSIX GC, 30-day default and opt-out; periodic cleanup wired | Started attempts retained without trusted stop proof |
| Deployment | Compose build/up/overlay validation and healthy localhost application reported | Fresh native Linux and GPU qualification not met |
| Resources | Failed BepiPred3 attempt measured 1,628,360,704-byte peak, 638.84 seconds, exit 1, OOMKilled=false | No successful inference capacity baseline |
| Storage/recovery | Upload quotas and backup guidance exist | Full output/cache quota and backup/restore rehearsal not met |

## Executed software checks

- Prior independent offline verifier: **205 passed, nine subtests, 58 skips**; 56 service-dependent checks were covered separately, and two pinned-source writer tests require vendor assets.
- Real PostgreSQL/Redis: **56 passed** (18 new security plus 38 existing backend/cleanup/bridge tests). Synthetic subprocesses test trusted control flow only.
- Recovery run of current frontend: **22 passed**, including two pagination regressions; earlier 20-test UI, TypeScript and Vite runs passed. Lead reports final frontend type/build pass and healthy deployed image prefix `b102f2a`.
- Prior verifier: **three live browser checks passed** and **nine proxy checks passed**. One earlier proxy run encountered a transient 502 during concurrent build/browser work; the subsequent run passed.
- EpiDope contributor: **37 parser/source-writer tests passed**, with synthetic scores and no model inference.
- Lead's final regressions: **136 unit tests plus nine subtests**, **71 parser/process tests**, and **two smoke CLI lazy-import tests** passed.

Counts overlap and must not be added as a unique total. `verification.md` distinguishes directly rerun recovery evidence from prior verifier/contributor/lead reports. No broader suites, model downloads, or database work were repeated during final handoff.

## Remaining scientific integration gaps

EpiDope native regions use >=0.818 with a minimum length of nine, while residue calls use >0.818; the shared validator must support this distinction before dispatch integration. DiscoTope currently supplies residue calls and no candidates; this is not completed consensus integration and does not justify inventing clusters. Full successful FASTA/PDB real-predictor E2E remains blocked.

## Acquisition decisions

The user explicitly chose to keep IEDB blocked on 2026-12-07 and removed that block on 2026-12-10; acquisition is now gated on license review rather than operator policy. No IEDB agreement was accepted or gated package downloaded. [iedb-acquisition.md](iedb-acquisition.md) records four official distributions and published checksum metadata. [legacy-acquisition.md](legacy-acquisition.md) records historical package leads and outstanding rights/registration gates. Registry coverage is not runnable adapter coverage.

## Host and evidence limits

The inspected host is Windows Docker Desktop running Linux x86-64 containers: eight logical CPUs and 8,015,708,160 bytes RAM (about 7.5 GiB). This is not a fresh native Linux server qualification. GPU execution is untested; hardware settings were not changed. BepiPred3's failed allocation and measured peak do not prove its container cap was exhausted.

A successful empty prediction is distinct from failure; blocked methods contribute neither positives nor negatives. Real smoke acceptance still requires repeatable offline inference with fixture/model/image hashes, configuration, commands, logs, timing and device evidence. See [release-gates.md](release-gates.md) for remaining engineering and operational work.
