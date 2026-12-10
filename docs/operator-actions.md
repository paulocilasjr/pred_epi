# Operator decisions and external prerequisites

The application is local-only and no predictor is currently ready. These actions
do not replace the unfinished engineering gates in `release-gates.md`.

| Item | Operator action | Current policy |
| --- | --- | --- |
| IEDB sequence and ElliPro | Review the Non-Profit OSL 3.0 and DTU/NetMHC terms for the exact versions you intend to use, then either supply lawfully acquired packages or give explicit acquisition authorization. | Operator block removed 2026-12-10; license review and authorized artifacts still required |
| BepiPred 2.0c | Obtain the exact authorized DTU archive and confirm private deployment and benchmarking rights. Supply it locally with its checksum. | No guessed command or replacement version |
| GraphBepi | Obtain clear code/checkpoint permissions for the intended use from the authors. | Public source visibility is not sufficient permission |
| SEMA and ScanNet decision rules | Approve a documented, scientifically justified binary candidate policy after reviewing the pinned model's score meaning. | No generic 0.5 threshold or visualization cutoff |
| EpiDope and DiscoTope external checkpoints | Establish applicable model terms and complete local artifacts/dependency qualification. | Parser tests are not inference proof |
| Historical methods | Follow the exact-version and archive inquiries in `legacy-acquisition.md`. | No newer-version substitution or remote fallback |
| Host capacity | Provide a quiet Linux host suitable for measured model qualification, or authorize an explicit local resource change if needed. | Current Docker memory about 7.5 GiB; no settings changed |

Do not paste tokens, restricted archives, or protein inputs into chat or external
prediction services. Keep assets under ignored `vendor/` and distribute neither
restricted weights nor private images publicly. No author inquiry, registration,
purchase or license acceptance has been performed on your behalf.

For the running local UI, read the `local` token from ignored `.env` on your own
machine. It is not reproduced in this report. Use `make down` to stop the platform
without deleting named data volumes.
