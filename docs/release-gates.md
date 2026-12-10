# Remaining release gates

**This repository is not an operational epitope-prediction release.** The local
application supports authenticated uploads/previews, registry readiness, durable
job infrastructure, coordinate contracts, consensus and exports. At this writing,
all 20 registered methods remain disabled. Do not change that by editing status
flags alone. `verification.md` records the final independently executed checks.

## Blocking implementation work

1. **Production predictor isolation and service integration.** The Celery task
   bridge is implemented and tested against PostgreSQL/Redis with synthetic
   subprocesses. Its native launcher deliberately fails closed: per-attempt
   filesystem, network and complete process-tree confinement is not implemented
   and verified. There is no production predictor service in base Compose.
   Namespace creation was denied under current container hardening; Landlock ABI
   7 is available but no policy/combined isolation implementation is qualified.
   Do not add a Docker socket or relax confinement as a shortcut.
2. **Real successful inference.** BepiPred3's actual network-disabled fixture run
   failed during checkpoint storage allocation. DiscoTope3 and EpiDope have
   source-based adapters and synthetic parser tests, not successful inference.
   Resolve actual artifacts/dependencies/permissions, run benign fixtures twice
   offline, verify identities and outputs, and record immutable evidence.
3. **Unimplemented/gated methods.** SEMA modes and ScanNet lack verified binary
   decision policies; their full adapters/runtimes are not integrated. BepiPred2
   and GraphBepi need authorized artifacts or rights. The operator block on IEDB
   acquisition was removed on 2026-12-10; those six methods still need license
   review and authorized packages. Optional historical engines remain unverified.
   The registry includes these methods, but registry coverage is not adapter coverage.
4. **Real scientific E2E.** Successful FASTA/PDB jobs, result-table/export browser
   checks with real predictors, and controlled real-worker partial failure remain
   untested. No synthetic result is used to represent a passing production job.

## Operational qualification still required

- Validate a fresh authorized native Linux host. Current evidence is from Linux
  containers on Windows Docker Desktop, not the specified deployment server.
- Measure successful per-tool memory/time, verify supported lengths/devices, and
  establish CPU/GPU scheduling. GPU/legacy overlays currently document disabled
  policy rather than runnable qualified predictor services.
- Integrate trustworthy process-stop evidence with retention/deletion. Expired
  leases or terminal states alone are not proof a process has stopped; cleanup
  conservatively retains started attempts without such proof.
- Complete tested backup/restore and quotas for all output/cache growth, not only
  uploaded bytes and per-result validation. Preserve private model/artifact stores.
- Audit dependency/model redistribution terms and immutable runtime locks; the
  application does not authorize public image publication.

## Operator decisions versus implementation defects

IEDB and historical licensed acquisitions may require an institutional decision
or author response. BepiPred3's failed allocation needs diagnosis and possibly
more available host memory; its measured peak does not prove the 5 GiB cap was
exhausted. The missing production sandbox is engineering work, not a license
question or proof Docker cannot support the design.

Useful evidence: `tool-status.md`, `iedb-acquisition.md`, `legacy-acquisition.md`,
`security-acceptance.md`, `browser-verification.md`, and individual worker READMEs.
Private failed-inference outputs remain under ignored `vendor/`.
