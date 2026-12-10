# Final verification handoff

Date: 2026-12-07. **Full release acceptance is NOT met: zero ready predictors; all 20 registered methods remain disabled.** Passing software tests do not establish successful prediction or scientific accuracy.

This report completes the interrupted verifier handoff. Earlier execution results are attributed to verifier message `msg-a1fb6679`, implementor discoveries, and the lead's recovery step `s6373`; they were not rerun wholesale during recovery. The recovery verifier inspected the pagination fix and retention wiring and ran the current 22 UI tests directly. No models were downloaded, database suites repeated, or commits created during recovery.

## Executed checks

Counts describe overlapping individual runs, not a unique combined total.

| Scope | Observed result | Evidence and limits |
| --- | --- | --- |
| Offline Python verifier | 205 passed, 9 subtests, 58 skipped | Prior verifier message. 56 database-dependent checks were covered separately; two pinned-source writer tests require the vendor mount. Synthetic fixtures are not inference. |
| Real PostgreSQL/Redis integration | 56 passed: 18 new security checks plus 38 existing backend/cleanup/bridge checks | Prior verifier message; existing checks took 145.94 seconds. Trusted synthetic subprocesses exercise orchestration, not production predictor isolation. |
| UI components, before pagination regression additions | 20 passed; TypeScript and Vite passed | Prior verifier message. |
| Current UI including pagination regressions | 22 passed across four files, exit 0, 6.19 seconds | Direct recovery run below; source mounted read-only into existing verifier image. |
| Live browser | 3 passed, 178.82 seconds | Prior verifier message against rebuilt application; real authenticated upload/preview API, synthetic FASTA/PDB inputs, zero-ready submission blocking. Not successful-inference E2E. Earlier browser run is documented in `browser-verification.md`. |
| Reverse proxy | 9 passed, 4.1 seconds | Prior verifier message. Initial run had one transient 502 during concurrent browser/build activity; subsequent run passed. Do not erase that initial failure. |
| EpiDope parser/source writer | 37 passed | Implementor reported two offline runs using pinned writer source with synthetic scores; recovery step confirms result. No model inference. |
| Final lead unit regression run | 136 passed, 9 subtests | Lead recovery handoff; overlaps other Python checks. |
| Final lead parser/process regressions | 71 passed | Lead recovery handoff; no database mutation or model inference. |
| Smoke CLI lazy-import regressions | 2 passed | Lead recovery handoff after fixing no-argument CLI dependency loading. |
| Final frontend build/deployment | TypeScript and Vite passed; image prefix `b102f2a` deployed healthy | Lead recovery handoff after pagination/type guards; not independently rebuilt during recovery. |

Direct recovery command (PowerShell, repository root):

```powershell
docker run --rm --network none --cpus 2 --memory 1536m --mount 'type=bind,source=C:\Users\4475918\project\pred_epi\frontend\src,target=/app/src,readonly' pred-epi-frontend-verify npm run test
```

Verifier image: `sha256:377a150084b63e2b4230d4762d122dc45f3779e1ea8e2e08d914181c46e0bbd9`. The two tests in `frontend/src/api.test.ts` verify page-local evidence alignment on later pages and rejection of missing evidence. `frontend/src/api.ts:68` now reads evidence by page-local index, with missing evidence/label guards. Recovery made no further source changes.

Reproduction entrypoints are `python scripts/deploy.py test`, the opt-in browser command in `browser-verification.md`, and the disposable-service fixtures in `tests/integration/`. Exact invocation transcripts for earlier runs are not reproduced here because the recovery handoff supplied results rather than all command lines. Default offline runs skip service-dependent tests; inspect skips rather than assuming integration coverage.

## Deployment and real inference evidence

Implementation evidence records successful Compose build/up and GPU/legacy overlay validation, Alembic migration/check, and dependency checks. The host UI returned HTTP 200 and readiness reported zero tools. API outbound TCP failed with ENETUNREACH; only the frontend has the edge network needed for host publishing. This is not proof all services are network-disabled. No Docker socket is mounted. Fresh native Linux deployment, GPU qualification, complete restart-persistence rehearsal, and backup/restore rehearsal are not established by this report.

BepiPred3's actual network-disabled upstream fixture attempt failed allocating checkpoint storage: exit 1, `OOMKilled=false`, recorded peak 1,628,360,704 bytes, elapsed 638.84 seconds. The prior verifier checked four artifact hashes. Evidence remains under ignored `vendor/bepipred3/offline-smoke-2`. The peak does not prove the configured memory cap was exhausted. No successful repeated inference, successful per-tool capacity measurement, or real FASTA/PDB prediction E2E is claimed.

## Final review findings

1. **Release blocker: production native isolation is missing.** `backend/app/jobs/worker.py:1` deliberately disables native execution until per-attempt filesystem/network/process-tree confinement is verified. The tested trusted lifecycle is not a safe production predictor launcher. All tools must remain disabled.
2. **Release blocker: successful real inference is absent.** BepiPred3 allocation failed; other adapters remain incomplete or gated. The user's IEDB block was removed on 2026-12-10, which lifts operator policy only: do not accept terms or acquire packages on their behalf without explicit per-acquisition authorization. See `tool-status.md` and `iedb-acquisition.md`.
3. **High: started-attempt cleanup lacks trusted stop proof.** `backend/app/jobs/cleanup.py:38` and `:64` conservatively retain started attempts because the lifecycle does not supply trustworthy `process_stopped_at`. Automatic retention is implemented and wired at `backend/app/jobs/dispatcher.py:54`, defaults to 30 days, and accepts an orchestrator-environment opt-out of `PRED_EPI_RETENTION_DAYS=0`. It cannot guarantee reclamation of started attempts; never replace stop proof with lease expiry.
4. **High before EpiDope activation: native and residue decisions differ at the boundary.** `workers/epidope/adapter.py:150` preserves native >=0.818/minimum-nine regions versus strict >0.818 residue calls. The shared candidate validator rejects the boundary combination. Native evidence integration remains blocked; changing the upstream operators is not a fix.
5. **High before DiscoTope activation: residue calls are not candidate integration.** `workers/discotope3/adapter.py:104` returns no candidates. Calls and missing masks are preserved, but production candidate/consensus reporting is not wired. Do not invent discontinuous clusters.
6. **Operational release gaps:** total output/cache growth quota, tested backup/restore, native Linux qualification and GPU scheduling remain open. Uploaded-byte quotas alone do not bound raw-output storage.

Review checked tracked changes against `main` and untracked implementation inventory. The repository started with only README/gitignore, so `git diff main --name-only` alone excludes most implementation files. Recovery was intentionally limited to the known findings and final handoff, not a new exhaustive source audit. No new features or readiness flags were introduced. The consolidated findings remain unresolved release gates, not unexplained test failures.
