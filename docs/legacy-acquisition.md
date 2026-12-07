# Optional historical method acquisition

Checked 2026-12-07, approximately 15:07-15:09 UTC. No method became ready. No registry or runtime code was changed, no prediction was submitted, no registration/license form was accepted, and no author was contacted. This is a bounded follow-up to `locks/upstream-audit.json`, not a claim that every possible archive was searched.

`locks/legacy-acquisition.json` records exact requested/resolved URLs, timestamps, response status/errors, measured documentation-body sizes and SHA-256 fingerprints, and per-method remediation. These are **documentation fingerprints, not predictor/model pins**. Page bodies were inspected in memory; only public metadata and selected findings are retained. HTTP sources are not transport-authenticated. Initial Python certificate-store errors were resolved with Windows system trust without disabling certificate verification.

## Acquisition outcomes

| Method | What was actually verified | Remaining gate |
| --- | --- | --- |
| ABCpred | Official GPSR standalone documentation; OSDDlinux package link `abcpred.deb`, HTTP HEAD 200, declared 1,667,060 bytes | Registration/rights review, exact package version and contents, trained models/dependencies, offline tests |
| BcePred | Official home links OSDDlinux; package link `bcepred.deb`, HTTP HEAD 200, declared 9,478 bytes | Registration/rights review, exact implementation and scale defaults, offline tests |
| iBCE-EL | Website, datasets, ReadMe, named author contacts | Exact local engine, trained ensemble and preprocessing not located on inspected pages |
| DiscoTope2 | Exact 2.0 service page reachable; DTU download catalog lists 3.0 and 1.1a | Obtain exact 2.0 offline distribution; neither listed release is a replacement |
| SEPPA3 | Published paper and its two server URLs | HTTP disconnections, HTTPS timeout/502 from this environment; exact offline engine and rights unverified |
| JamesonWolf | DNASTAR Protean 3D page with pricing/trial links | Remains excluded; lawful existing license and supported integration not verified |

The two Debian files were **not downloaded**. Their sizes are HEAD `Content-Length`, not measured archive sizes; their SHA-256 values are deliberately null. Both HEAD responses reported `Last-Modified: Wed, 23 Oct 2013 10:56:51 GMT`. A timestamp or filename is not an algorithm version or package-content identity.

## ABCpred and BcePred: concrete distribution leads

- [GPSR standalone manual](https://webs.iiitd.edu.in/raghava/gpsr/Standalone_softwares.htm) describes ABCpred and ANN assets under `svm_models/abcpred/neural10` through `neural20`. Its ABCpred command is printed as `perl polyapred`; do not implement that unverified command. The later [OSDD standalone inventory](http://osddlinux.osdd.net/stand.php) names `abcpred.pl` and `bcepred.pl`, but these are documented names, not inspected executable entrypoints.
- The [GPSR download page](https://webs.iiitd.edu.in/raghava/gpsr/download.html) links the base 1.0 package and ESLpred/ESLpred2/HSLpred modules. It does not supply an ABCpred-specific archive link in the inspected document. Do not invent `gpsr_abcpred` URLs or treat the base package as the trained engine.
- [BcePred's official home](https://webs.iiitd.edu.in/raghava/bcepred/) links OSDDlinux for standalone, Galaxy and local versions. Its [package repository](http://osddlinux.osdd.net/prepo.php) explicitly links [abcpred.deb](http://osddlinux.osdd.net/repo/abcpred.deb) and [bcepred.deb](http://osddlinux.osdd.net/repo/bcepred.deb).
- [GPSR's licence](https://webs.iiitd.edu.in/raghava/gpsr/licence.html) states GPL-3.0-or-later for GPSR. Do not extend that conclusion automatically to separate OSDD packages, models or third-party dependencies. [OSDDlinux's licence page](http://osddlinux.osdd.net/license.php) grants educational/research/non-profit use, copying and modification but prohibits third-party distribution and refers to component authors' rights. Its [download page](http://osddlinux.osdd.net/down.php) requests registration before downloading. No registration was submitted and no executable package was fetched around that request.

**Next action:** use the author address `raghava@iiitd.ac.in` published on the [ABCpred team page](https://webs.iiitd.edu.in/raghava/abcpred/ABC_team.html) and [BcePred team page](https://webs.iiitd.edu.in/raghava/bcepred/bcepred_team.html). Ask whether these exact Debian archives are the supported historical engines, whether intended use/containerization is permitted, how registration should be completed, and which code/model/dependency licenses apply. Request author-confirmed hashes and exact versions. Preserve any subsequently approved restricted packages under ignored `vendor/`, not in public source control or published images. Inspect without installing on the host; do not execute downloaded maintainer scripts during acquisition.

## iBCE-EL: datasets are not an engine

The [Data Sets page](http://thegleelab.org/iBCE-EL/iBCEData.html) links positive/negative training and independent datasets and full-length sequences. The [ReadMe](http://thegleelab.org/iBCE-EL/iBCEtutorial.html) describes web submission, not a standalone download. Website HTML/JavaScript and downloadable training data cannot establish local inference readiness; retraining would be a different, unverified artifact.

The [contact page](http://thegleelab.org/iBCE-EL/iBCEcontact.html) names Balachandran Manavalan (`bala.msuman@gmail.com`) and Gwang Lee (`glee@ajou.ac.kr`). Request the exact published engine, trained extremely-randomized-tree/gradient-boosting ensemble, feature extraction/preprocessing, dependency versions, decision threshold, peptide versus full-protein semantics, reference fixture outputs and explicit code/model permissions. The home page lists a different address; the contact-page provenance is recorded rather than silently merging addresses.

## DiscoTope2: do not substitute releases

The [DTU software catalog](https://services.healthtech.dtu.dk/software.php) lists DiscoTope 3.0 and 1.1a. The [DiscoTope-2.0 service page](https://services.healthtech.dtu.dk/services/DiscoTope-2.0/) is reachable, but the inspected page does not establish an available offline archive. Its Getting Help section names Morten Nielsen for scientific correspondence and Technical Support for software issues.

Ask through those documented channels for the exact **2.0** offline source/engine, dependency versions, threshold semantics, license/redistribution conditions and matching fixtures. Do not alter a download-request query to pretend a 2.0 package exists, use 1.1a, or label DiscoTope 3.0 output as 2.0.

## SEPPA3: distinguish results and viewers from prediction code

The [2019 paper, DOI 10.1093/nar/gkz413](https://doi.org/10.1093/nar/gkz413), links `http://bidd2.nus.edu.sg/SEPPA3/` and `http://www.badd-cao.net/seppa3/index.html`. Both HTTP checks ended with remote disconnection. The corresponding HTTPS checks returned a read timeout and HTTP 502 respectively. These are observations from this workstation/network, not proof that the sites are unavailable everywhere.

The paper describes downloadable **result PDBs** and Jsmol visualization, which are not the predictor engine. Its article CC-BY license does not establish code/model licensing. Contact corresponding authors Zhiwei Cao or Tianyi Qiu through the article for exact SEPPA 3.0 engine/source, parameters, glycosylation and solvent-accessibility processing, third-party dependencies, threshold and fixture outputs, and explicit use/redistribution rights. No alternate-version substitution or external prediction submission is permitted.

## JamesonWolf: excluded

The [Protean 3D product page](https://www.dnastar.com/software/lasergene/protean-3d/) presents pricing and free-trial routes. No trial was requested and no purchase was made. Neither a trial nor a published algorithm description supplies a verified supported headless integration and deployment license. Reconsider only if an authorized user supplies an existing lawful license and vendor-supported local automation terms; otherwise keep excluded.

## Inquiry checklist and verification

No inquiry has been sent. A future authorized inquiry should name the exact historical method/version and request: archive URL and author checksum; engine/source and trained assets; code, model and dependency rights; supported offline command and platforms; reference input/output; threshold semantics; and explicit container/redistribution restrictions. Do not include user protein sequences or structures.

Live documentation GETs and candidate-package HEADs were executed. `python scripts/audit_registry_test.py` passed all nine existing tests (0.079 seconds), confirming the unchanged registry/source evidence still satisfies its checks. Additional executed metadata assertions checked six unique methods, source references, timestamps, measured body hashes and sizes, package-HEAD semantics and absent acquisition/readiness claims. No predictor was run. Exact package versions, package/model hashes, runnable entrypoints, output mappings and offline parity remain unverified.

The requested `apply_patch` utility was unavailable on this Windows host; the two new artifacts were created with the platform's specialized file-writing tool instead. No existing files were overwritten.
