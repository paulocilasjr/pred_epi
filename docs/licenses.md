# Upstream licensing audit

Audited 2026-12-07T14:44:52.534327+00:00. This is a source-evidence inventory, not legal advice or acceptance of a license.

Code, checkpoints, pretrained embeddings, datasets and transitive dependencies can have different terms. A repository license does not automatically authorize external assets. No licensed archive or model weights were acquired during Phase 0. Restricted assets must later be stored under ignored `vendor/` or a private model cache; do not publish them in git or images.

| Methods | Code evidence | Model/weight evidence | Dependency evidence / action |
| --- | --- | --- | --- |
| bepipred3 | custom academic noncommercial. Root README grants noncommercial academic use for code/data; nested pip/Version12_7/BP3/LICENSE is MIT, not assumed to override root scope. [Pinned source](https://github.com/UberClifford/BepiPred-3.0/tree/98bedf2471e04766c981585180c20da7961c6804) | No model-byte hashes or separate external weight grant verified. | Review ESM-2 and PyTorch. No runtime lock/license acceptance completed. |
| epidope | MIT. Root LICENSE verified; separately supplied ELMo weights and dependencies require individual review. [Pinned source](https://github.com/rnajena/EpiDope/tree/820e4bc90e533d6ab656f33375aa34eb81ccca8b) | No model-byte hashes or separate external weight grant verified. | Review ELMo, Keras/TensorFlow, conda channel packages. No runtime lock/license acceptance completed. |
| sema1d, sema3d | MIT (README notice). README includes MIT grant with AYLIEN 2016 notice; external SEMA/Foldseek/SaProt weights not automatically covered. [Pinned source](https://github.com/AIRI-Institute/SEMAi/tree/a153165133062ec17740f12c67ad172b06693a81) | No model-byte hashes or separate external weight grant verified. | Review ESM-2, SaProt, bundled Foldseek binary and utilities. No runtime lock/license acceptance completed. |
| discotope3 | CC-BY-NC-4.0. Root LICENSE verified; ESM-IF1 and external/model assets reviewed separately. [Pinned source](https://github.com/Magnushhoie/DiscoTope-3.0/tree/35d9f2e55f97eaba2a7acefbc394db58fb9670bc) | No model-byte hashes or separate external weight grant verified. | Review ESM-IF1, XGBoost, GAM assets and PyTorch. No runtime lock/license acceptance completed. |
| scannet | Apache-2.0. Root LICENSE verified; checkpoint/dependency terms and attribution still require review. [Pinned source](https://github.com/jertubiana/ScanNet/tree/a61623cd98d243c2ff4cd03fc3619d2d22ec50e7) | No model-byte hashes or separate external weight grant verified. | Review legacy TensorFlow/Keras and checkpoint terms. No runtime lock/license acceptance completed. |
| graphbepi | Unverified: no LICENSE in tree. Ask GraphBepi authors for local code and checkpoint permission. [Pinned source](https://github.com/biomed-AI/GraphBepi/tree/a790e4d3fc1ebc1647423e3fa77a2d64fd23679d) | No model-byte hashes or separate external weight grant verified. | Review bundled DSSP 2.0.4, fair-esm, Torch and Lightning. No runtime lock/license acceptance completed. |
| BepiPred2 | DTU exact 2.0c request form linked from official service; authorized archive absent. | Not supplied. | Institutional approval and shipped terms required. |
| Kolaskar and four IEDB scales | Legacy page presents NetMHC 3.0 plus Non-Profit OSL 3.0 terms; clarify applicable package. | Package not acquired. | NG hosted docs do not authorize a standalone distribution. |
| ElliPro | Official page has same NetMHC 3.0 mismatch; do not accept on user behalf. | JAR/NG archive not acquired. | Obtain written clarification and exact package terms. |
| ABCpred, BcePred, iBCE-EL | Public method descriptions are not a verified software license. | Exact authorized binaries/checkpoints absent. | Ask authors/distribution owners; no remote inference fallback. |
| DiscoTope2 | Requested 2.0 not listed on inspected official download index. | Exact release absent. | Obtain exact authorized release; do not substitute 1.1a/3.0. |
| SEPPA3 | Publication is not a license to an unverified offline engine. | No local engine verified. | Request software/asset permission, not just article reuse permission. |
| Jameson-Wolf | DNASTAR product page advertises licensing/trial. Excluded. | No licensed assets supplied. | Paid license and headless integration need separate user authorization. |

All entries retain `license_status=review_required` and structured component statuses. `source_notice_reviewed` means the text was read, not that all deployment conditions were approved. MIT/Apache/CC notices and exact public responses are retained in `locks/upstream-audit.json`; source-byte hashes and pinned URLs are in `locks/upstream-pins.json`.

No dependency or weight license is inferred from GitHub metadata. SHA-256 of source text is not a model checksum. Source tree presence is not a complete binary download or license validation.
