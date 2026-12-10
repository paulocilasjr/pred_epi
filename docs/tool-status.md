# Tool audit and readiness

Source audit: 2026-12-07T14:44:52.534327+00:00. **0 of 20 methods ready; every method is disabled.**

## Implementation update: actual runtime attempts

The source-audit table below records the initial acquisition state. Subsequent
work acquired additional private artifacts; the following observations supersede
its statements that no runtime build or model download had occurred. The registry
remains disabled: none of these attempts is a successful predictor smoke test.

| Method/component | Actual outcome | Remediation / human action |
| --- | --- | --- |
| BepiPred3 | Pinned sources, fold checkpoints and ESM-2 assets acquired and hashed; offline image built. First real fixture run failed on `Unsupported global: GLOBAL argparse.Namespace`; narrowly allowlisting that inert metadata class fixed this error without disabling weights-only loading. Retry failed in checkpoint storage loading with `OSError: [Errno 12] Cannot allocate memory`. | Retry on a quiet adequately provisioned Linux host, keeping source/model identities and TLS/checkpoint checks. Host capacity adjustment requires operator action; root allocation cause remains unresolved. |
| BepiPred3 measured retry | `vendor/bepipred3/offline-smoke-2`: 638.84195 seconds, cgroup peak 1,628,360,704 bytes, exit 1, `OOMKilled=false`, `NetworkMode=none`; configured cap 5 GiB. | Do not characterize this as proof the container memory limit was exhausted. Failed normalized result and raw logs are retained privately. |
| EpiDope | Source-faithful native TSV parser and legacy JSON sidecar tested (37 synthetic parser/protocol cases); official image digest resolved. No real model inference executed. | Pretrained ELMo terms, image/source parity and runtime environment remain unverified. Native `>=0.818` intervals versus `>0.818` residue-mask semantics require explicit integration handling. See `workers/epidope/qualification.json`. |
| IEDB sequence/ElliPro | Exact official package directories and checksum metadata identified; no package acquired. The user's **Keep IEDB blocked** decision was removed on 2026-12-10; the license-review blocker is independent of it and still stands. | Institutional review of applicable terms and subsequent explicit acquisition authorization; see `iedb-acquisition.md`. |
| Production Celery inference | Lifecycle bridge implemented and exercised with synthetic infrastructure processes against real PostgreSQL/Redis. Actual predictor launch remains disabled. Non-root container probe: `unshare failed: Operation not permitted`; bubblewrap absent. | Implement and verify a supported per-attempt filesystem/network/process-tree sandbox without Docker socket. This is an unmet implementation gate, not a user license problem. Do not enable shared-volume native execution as a shortcut. |

The platform itself serves uploads/readiness at localhost; that does not make any
predictor ready. Main scientific end-to-end acceptance remains unmet. Source
acquisition, parser tests, dependency resolution and a healthy UI are distinct
from successful network-disabled inference.

This is a Phase 0 source/acquisition audit, not a successful installation or inference report. Six repository HEAD revisions were resolved through GitHub CLI and their cited source files captured with SHA-256 hashes. Eleven official pages returned HTTP 200; HTTP success does not establish permission, an offline engine, or working inference. No sequence was submitted to any remote service. No model weights, licensed package or container image was downloaded. No license acceptance was performed.

## Registry interface

`registry/tools.yaml` uses JSON syntax (valid YAML 1.2): root `schema_version`, `audited_at`, `policy`, `tools`. Each tool has the fields requested in the implementation specification plus `profile`, `category`, structured `blockers`, separate `license_details`, `entrypoint`, `evidence_refs`, `fixture` and unverified `limits`. Unknowns are null/empty, not guessed. `input_types` uses `FASTA`, `PDB`, or `PEPTIDE`; consumers should normalize case. `supported_devices=[]` means no device has been tested, not that the algorithm cannot run on any device. All `enabled=false`; the application must refuse execution until readiness gates pass.

SHA-256 values in `locks/upstream-pins.json` identify inspected source bytes, **not model weights**. `locks/upstream-audit.json` contains exact captured public API/page responses, pinned file texts and acquisition errors. This is evidence storage, not executable vendored upstream code. Do not import or execute its contents.

## Method status

| ID | Profile | State | Source / exact observed blocker | Remediation | Human action |
| --- | --- | --- | --- | --- | --- |
| `bepipred2` | core | `needs_license` | [BepiPred 2.0c](https://services.healthtech.dtu.dk/services/BepiPred-2.0/): Official service links an exact 2.0c ALL request form; no authorized archive supplied. | Human: obtain 2.0c through DTU and approve site/deployment terms; supply ignored vendor archive and SHA-256. | Yes |
| `bepipred3` | core | `needs_artifact` | [BepiPred 3.0](https://github.com/UberClifford/BepiPred-3.0): Pinned source and >= 0.1512 vt_pred boundary verified; five FFNN checkpoints and external ESM-2 assets not acquired/hashed or tested. | Acquire approved root distribution and ESM-2 assets, clarify nested MIT versus root noncommercial scope, build isolated runtime and run offline fixture. | Yes |
| `kolaskar` | core | `needs_license` | [Kolaskar-Tongaonkar](https://tools.iedb.org/bcell/download/): Legacy page requires acceptance for NetMHC 3.0 plus Non-Profit OSL 3.0 despite B-cell heading. NG download page returned an application shell; no standalone archive acquired. | Human: clarify applicable IEDB package terms and obtain exact standalone release. Then inspect selectors, windows, edge treatment and threshold implementation. | Yes |
| `epidope` | core | `needs_threshold` | [EpiDope](https://github.com/rnajena/EpiDope): Source disagrees at equality: score_bool uses >0.818, native output_results uses >=0.818 and >=9-residue regions. Weights and legacy runtime not tested. | Define an explicit source-faithful native-region versus residue-call policy; preserve native length filtering. Review ELMo/model terms, pin all assets and run offline fixture. | Yes |
| `sema1d` | core | `needs_threshold` | [SEMA-1D](https://github.com/AIRI-Institute/SEMAi): Pinned README identifies SEMA 2.0 and notebook entrypoints; scores are log-scaled expected contacts, with no binary cutoff verified. External weights and their terms remain unverified. | Human: approve scientifically justified threshold policy and weight terms. Inspect notebooks, prefetch five checkpoints per mode and base models, test isolated runtime offline. | Yes |
| `discotope3` | core | `needs_artifact` | [DiscoTope 3.0](https://github.com/Magnushhoie/DiscoTope-3.0): Pinned source confirms calibrated_score >=0.90 and solved/alphafold argument; models.zip and ESM-IF1 assets not acquired/hashed or tested. | Review model/dependency terms, fetch exact assets and test selected-chain output mapping and offline inference. | No acquisition approval identified; review remains required |
| `ellipro` | core | `needs_license` | [ElliPro](https://tools.iedb.org/ellipro/download/): Official ElliPro standalone page displays NetMHC 3.0 agreement plus Non-Profit OSL 3.0. No license acceptance performed; JAR not acquired. | Human: obtain IEDB clarification and authorized ElliPro JAR/NG package, then discover help/output and run real chain fixture. | Yes |
| `scannet` | core | `needs_threshold` | [ScanNet epitope mode](https://github.com/jertubiana/ScanNet): Epitope/noMSA mode verified. Chimera visualization levels [0.05,...,0.35] are not a unique binary decision rule. Model/runtime/weight terms not tested. | Human: approve documented epitope classification policy. Audit PAI_noMSA checkpoint terms and isolate legacy TensorFlow/Keras before offline inference. | Yes |
| `sema3d` | core | `needs_threshold` | [SEMA-3D](https://github.com/AIRI-Institute/SEMAi): Pinned README identifies SEMA 2.0 and notebook entrypoints; scores are log-scaled expected contacts, with no binary cutoff verified. External weights and their terms remain unverified. | Human: approve scientifically justified threshold policy and weight terms. Inspect notebooks, prefetch five checkpoints per mode and base models, test isolated runtime offline. | Yes |
| `graphbepi` | core | `needs_license` | [GraphBepi](https://github.com/biomed-AI/GraphBepi): Root LICENSE request returned gh: Not Found (HTTP 404); recursive tree has no license file. Checkpoint present in tree; permission not established. | Human: request code/checkpoint permission from authors. Audit DSSP/ESM terms, then GPU runtime and offline selected-PDB fixture. | Yes |
| `emini` | optional_scale | `needs_license` | [Emini surface accessibility](https://tools.iedb.org/bcell/download/): Legacy page requires acceptance for NetMHC 3.0 plus Non-Profit OSL 3.0 despite B-cell heading. NG download page returned an application shell; no standalone archive acquired. | Human: clarify applicable IEDB package terms and obtain exact standalone release. Then inspect selectors, windows, edge treatment and threshold implementation. | Yes |
| `parker` | optional_scale | `needs_license` | [Parker hydrophilicity](https://tools.iedb.org/bcell/download/): Legacy page requires acceptance for NetMHC 3.0 plus Non-Profit OSL 3.0 despite B-cell heading. NG download page returned an application shell; no standalone archive acquired. | Human: clarify applicable IEDB package terms and obtain exact standalone release. Then inspect selectors, windows, edge treatment and threshold implementation. | Yes |
| `chou_fasman` | optional_scale | `needs_license` | [Chou-Fasman beta-turn propensity](https://tools.iedb.org/bcell/download/): Legacy page requires acceptance for NetMHC 3.0 plus Non-Profit OSL 3.0 despite B-cell heading. NG download page returned an application shell; no standalone archive acquired. | Human: clarify applicable IEDB package terms and obtain exact standalone release. Then inspect selectors, windows, edge treatment and threshold implementation. | Yes |
| `karplus_schulz` | optional_scale | `needs_license` | [Karplus-Schulz flexibility](https://tools.iedb.org/bcell/download/): Legacy page requires acceptance for NetMHC 3.0 plus Non-Profit OSL 3.0 despite B-cell heading. NG download page returned an application shell; no standalone archive acquired. | Human: clarify applicable IEDB package terms and obtain exact standalone release. Then inspect selectors, windows, edge treatment and threshold implementation. | Yes |
| `abcpred` | optional_legacy | `needs_artifact` | [ABCpred](https://webs.iiitd.edu.in/raghava/gpsr/Standalone_softwares.htm): Official GPSR page describes ABCpred standalone but no exact authorized archive/executable was acquired or tested. | Human: obtain original ABCpred archive and terms; inspect actual executable rather than trusting historical mismatched command example. | Yes |
| `bcepred` | optional_legacy | `needs_artifact` | [BcePred](https://webs.iiitd.edu.in/raghava/bcepred/): Official page links OSDDlinux for standalone/local version and describes combined-property 2.38 threshold; exact engine and its boundary semantics remain unverified. | Human: obtain BcePred offline distribution and terms; verify requested property configuration and actual output coordinates. | Yes |
| `ibce_el` | optional_legacy | `needs_artifact` | [iBCE-EL](http://thegleelab.org/iBCE-EL/): Official page describes a web-based peptide classifier; no standalone engine, code license or model archive verified. | Human: request local code, complete models, license and peptide-output specification from authors; no web prediction fallback. | Yes |
| `discotope2` | optional_legacy | `needs_artifact` | [DiscoTope 2.0](https://services.healthtech.dtu.dk/software.php): Official software index lists DiscoTope 3.0 and 1.1a, not the requested 2.0 standalone release. | Human: request authorized exact 2.0 release and terms; do not substitute 1.1a or 3.0. | Yes |
| `seppa3` | optional_legacy | `needs_artifact` | [SEPPA 3.0](https://doi.org/10.1093/nar/gkz413): Official publication advertises a web server with batch query; this does not establish a local prediction engine. | Human: request SEPPA 3.0 offline engine, model assets and software license from authors; publication license is not software permission. | Yes |
| `jameson_wolf` | excluded | `disabled` | [Jameson-Wolf / Protean 3D](https://www.dnastar.com/software/lasergene/protean-3d/): Official Protean 3D product page advertises licensing/trial; no lawful headless integration verified and paid software is excluded. | No automatic action. Remain excluded unless user separately supplies lawful license and supported integration. | Yes |

## Resolved source revisions

| Source | Revision |
| --- | --- |
| [UberClifford/BepiPred-3.0](https://github.com/UberClifford/BepiPred-3.0/tree/98bedf2471e04766c981585180c20da7961c6804) | `98bedf2471e04766c981585180c20da7961c6804` |
| [rnajena/EpiDope](https://github.com/rnajena/EpiDope/tree/820e4bc90e533d6ab656f33375aa34eb81ccca8b) | `820e4bc90e533d6ab656f33375aa34eb81ccca8b` |
| [AIRI-Institute/SEMAi](https://github.com/AIRI-Institute/SEMAi/tree/a153165133062ec17740f12c67ad172b06693a81) | `a153165133062ec17740f12c67ad172b06693a81` |
| [Magnushhoie/DiscoTope-3.0](https://github.com/Magnushhoie/DiscoTope-3.0/tree/35d9f2e55f97eaba2a7acefbc394db58fb9670bc) | `35d9f2e55f97eaba2a7acefbc394db58fb9670bc` |
| [jertubiana/ScanNet](https://github.com/jertubiana/ScanNet/tree/a61623cd98d243c2ff4cd03fc3619d2d22ec50e7) | `a61623cd98d243c2ff4cd03fc3619d2d22ec50e7` |
| [biomed-AI/GraphBepi](https://github.com/biomed-AI/GraphBepi/tree/a790e4d3fc1ebc1647423e3fa77a2d64fd23679d) | `a790e4d3fc1ebc1647423e3fa77a2d64fd23679d` |

## Verified source semantics (not inference verification)

- BepiPred3: `bp3/bepipred3.py:479` uses `>= 0.1512` on ensemble mean probabilities in variable-threshold mode. `bepipred3_CLI.py` supports the recorded argv. Read the actual pinned README: it says Python 3.8.8, not the Python 3.10 suggested by the initial specification. Root noncommercial terms and nested pip MIT terms have different apparent scope. Do not silently use the latter to override the former.
- EpiDope: `epidope/epidope2.py:308` computes `score > threshold`, but `output_results` at line 376 uses `>=`. Native intervals use 1-based inclusive coordinates with the upstream `end-start >= 8` length filter. Preserve native intervals and record a separately approved call interpretation; never turn the sliced presentation FASTA into the primary regions. The pinned Dockerfile installs Python 3.6 and package 0.3 from moving conda channels; it is not a reproducible source build.
- DiscoTope3: `discotope3/main.py:465` uses calibrated score `>=0.90`. Source documents solved versus AlphaFold structure modes and relative residue indices. Current README lists Python 3.14; legacy package assumptions must not be copied unchecked. Actual model compatibility remains untested.
- GraphBepi: `test.py:31,127` sets default 0.1763 and strictly `>`; checkpoint `model/BCE_633_GraphBepi/model_-1.ckpt` exists in source tree, but presence is not licensing permission or proof of complete usable bytes. README specifies DSSP 2.0.4 and a GPU example.
- SEMA: pinned root identifies **SEMA 2.0**. `epitopes_prediction/README.md` links five ESM2-3B checkpoints for SEMA-1D, five SaProt checkpoints for SEMA-3D, and inference notebooks. README has a doubled `.ipynb.ipynb` link for 1D; the actual source tree has the single-extension notebook. No notebook execution, model download, or binary decision policy was verified. Do not substitute a generic 0.5.
- ScanNet: `predict_bindingsites.py:755-763` chooses epitope model and no-MSA branch. Visualization levels are not evidence for a unique binary cutoff. Root README specifies Python 3.6.12. Checkpoints and runtime require separate audit.
- IEDB NG sequence documentation explicitly calls these physicochemical scales, says no fixed threshold for Kolaskar/Parker/Chou-Fasman/Karplus-Schulz, and describes Emini `S_n > 1.0` for a hexapeptide. These hosted documentation statements are not a verified standalone release rule. The NG linear epitope table only displays at least five consecutive residues; do not import that display filter into platform consensus.

## Fixtures and outputs still to verify

| Source | Located public fixture / output evidence | Remaining gate |
| --- | --- | --- |
| BepiPred3 | `example_antigens/example_antigens.fasta`; README describes `raw_output.csv`, prediction FASTA | Acquire/hash models, verify sequence lengths, exact columns and offline residue identity |
| EpiDope | Source writes `predicted_epitopes.csv`, `epidope_scores.csv` with tab delimiters | Obtain a benign fixture and expected native output, resolve equality policy |
| SEMA | `epitopes_prediction/data/test_pdb.pdb`; inference notebook paths | Review notebook APIs/weights/thresholds and actual output schema |
| DiscoTope3 | `data/example_pdbs_solved/7c4s.pdb`; source documents per-chain CSV | Hash assets, verify canonical mapping and offline run |
| ScanNet | README local PDB `_A` syntax, prediction CSV writer | Acquire public local chain fixture and epitope checkpoint; verify no network and decision policy |
| GraphBepi | `example/7s2r_A.pdb`, `example/test.fasta` | Obtain permission, then PDB-only fixture and GPU/device test |

## Exact acquisition errors and environment constraints

- `winget install --id GitHub.cli --exact --scope user ...` failed: `0x8a15000f : Data required by the source is missing`. Recovered by downloading the official portable `gh_2.63.2_windows_amd64.zip` to the user temporary directory. No administrator installation or host setting change.
- Initial `gh api ...` failed: `To get started with GitHub CLI, please run: gh auth login`. Credential inventory was empty. Public read-only requests succeeded using an explicit anonymous authorization scheme (`GH_TOKEN=anonymous-public-api`, `-H "Authorization: anonymous"`); the value is a nonsecret CLI sentinel, not a credential. An empty Authorization override attempt returned `Bad credentials (HTTP 401)`. Do not reuse this pattern for private endpoints.
- Root `LICENSE` requests for BepiPred3, SEMA and GraphBepi returned `gh: Not Found (HTTP 404)`. BepiPred3 and SEMA licensing notices were found in README; BepiPred3 also has nested pip MIT license. GraphBepi permission remains unresolved. GraphBepi root `requirements.txt` also returned 404; dependency versions are listed in README.
- All eleven requested official pages returned HTTP 200. The NG download page is a client application shell, not an acquired archive. License forms were not accepted. Do not characterize missing binaries as download failures: they were not acquired because release/permission gates remain unresolved.
- Available host capacity was reported in the approved plan as 8 Docker CPUs and approximately 7.5 GiB RAM. No heavy model build or inference was attempted by this audit. These are not measured predictor resource requirements. GPU and native Linux release gates remain unverified.
- `apply_patch` was unavailable in the tool host; specialized Write/Edit tools were used. No Git commits or changes outside assigned registry/audit/lock/license files were made.

## Reproduction and verification

On this Windows host, with a lawful portable GitHub CLI available:

```powershell
python scripts/audit_upstreams.py --gh "C:\path\to\gh.exe" --output locks/upstream-audit.json
python scripts/audit_upstreams.py --gh "C:\path\to\gh.exe" --output locks/upstream-audit.json --resume --skip-pages
python scripts/audit_registry_test.py
```

The audit script resolves current upstream HEAD on a fresh run; it does not silently update approved registry pins. Review any changed revision before regenerating the registry. `--resume` retains captured revisions/errors and only requests missing repository files; remove the relevant evidence entry deliberately to retry an error. Page acquisition currently uses PowerShell, while the offline registry verifier uses Python standard library only.

The verifier checks the real checked-in registry, source hashes and pin consistency, all 20 IDs, profile/family semantics, disabled readiness, no fabricated model/image hashes, and source-backed comparison operators. It includes mutation tests for invalid readiness, missing methods and tampered provenance. Passing it is **not** a predictor smoke test.
