# IEDB standalone acquisition follow-up

Checked 2026-12-07. **Public package locations are resolved; acquisition still requires human license review/authorization.** No archive/JAR was downloaded, no license was accepted, no prediction endpoint was called, and no method became ready. Only this document and `locks/iedb-acquisition.json` were changed. The lock records 21 successful public metadata GETs and response-body SHA-256 fingerprints; these fingerprints are not predictor/model hashes.

**Operator decision, 2026-12-10:** the user removed the **Keep IEDB blocked**
decision recorded on 2026-12-07. Operator policy no longer bars acquisition of
these distributions.

Removing that block is not license acceptance and not acquisition authorization.
The NG UI states that downloading implies agreement to all applicable licenses,
so its "Agree and Download" route commits the downloading institution. A human
must still review the linked terms, establish which additional DTU/NetMHC
conditions apply to these exact versions, and authorize the fetch explicitly. No
agreement has been accepted and no archive downloaded on the user's behalf. The
release metadata below remains guidance, not acquisition authorization.

## What the NG application actually says

The [NG download page](https://nextgen-tools.iedb.org/download-all) serves an application shell. Its publicly linked [main.js](https://nextgen-tools.iedb.org/main.js) contains the download component, descriptions, license links and acquisition routes. This is static public UI inspection, not execution of prediction endpoints or license buttons.

- All standalone tools are described as distributed under [Non-Profit OSL 3.0](https://nextgen-tools.iedb.org/assets/LICENSES/LICENSE-NonProfitOSL3).
- Some DTU-developed tools have [additional terms](https://nextgen-tools.iedb.org/assets/LICENSES/LICENSE-DTU). That document explicitly identifies **NetMHC 3.0**, including in its definition of Licensed Software. The UI does not map these additional terms to individual B-cell package components. The legacy mismatch therefore is not resolved merely by switching to NG.
- The UI states: **"By downloading the tools, you are implicitly agreeing to the terms of all applicable licenses."** Its button says **"Agree and Download"**. Neither that button nor the equivalent `retrieve_package.php` routes were invoked.
- The UI links a public directory of all versions. Those directory listings and their small checksum metadata files were inspected, but direct archive links were not used to evade the stated acceptance requirement.
- Do not interpret the name Non-Profit OSL as itself proving an academic-only usage rule. Its section 17 concerns licensor representations and distribution conditions. The UI separately describes academic availability; exact shipped notices and additional component terms remain unverified. This document is not legal advice.

The current [legacy ElliPro page](https://tools.iedb.org/ellipro/download/) also has an Agree and Download button and the same NetMHC-oriented license text. It links the public ElliPro version directory and the NG page.

## Concrete public release inventory

These are **listed releases**, not inspected package contents or verified installed algorithm versions. Human-readable sizes come from directory listings, not measured package bytes. The mutable `LATEST` targets and retrieval-script choices were not resolved.

| Distribution | Version directory | Listed file | Display size | Published MD5 (not locally verified) |
| --- | --- | --- | --- | --- |
| NG sequence | [v0.1.2-beta](https://downloads.iedb.org/nextgen-tools/bcell_sequence/v0.1.2-beta/) | `IEDB_NG_BCELL-SEQUENCE-INPUT-v0.1.2-beta.tar.gz` | 7.6M | `6c02685708ab596559ba96f14abf6ffd` |
| NG structure | [v0.1.3-beta](https://downloads.iedb.org/nextgen-tools/bcell_structure/v0.1.3-beta/) | `IEDB_NG_BCELL-STRUCTURE-INPUT-v0.1.3-beta.tar.gz` | 30M | `315309be2f8f9655751a37f1f14e6423` |
| Classic B-cell | [3.1](https://downloads.iedb.org/tools/bcell/3.1/) | `IEDB_BCell-3.1.tar.gz` | 91M | `d60bd21d8144c31225151a6af24d0997` |
| Classic ElliPro | [1.0](https://downloads.iedb.org/tools/ellipro/1.0/) | `ElliPro.jar` | 19M | `e96b2cc3c6b7892e386d41cebc5b62e6` |

Each listed directory contains an `MD5SUM` file. All four metadata values are 32-character hexadecimal tokens; none was verified against package bytes. Exact metadata responses and their SHA-256 fingerprints are recorded separately in the JSON lock. MD5 is not a substitute for an independently computed SHA-256 acquisition pin.

The discovery chain was the public NG UI's `https://downloads.iedb.org/tools/` link, that directory's root link, the root's `nextgen-tools/` entry, then named B-cell directories and explicitly listed version directories. No unlinked package filename, endpoint or license bypass was guessed.

## Actionable worker handoff

The public UI describes NG sequence as wrapping scale-based and ML-based residue predictors. NG structure explicitly includes ElliPro and Discotope. Classic sequence is described as six scale-based methods. These descriptions do not establish exact package method versions or selectors.

For Classic ElliPro, the UI says a PDB ID or local PDB path is accepted, that usage instructions appear when invoked without parameters, and that the web tool's initial template-finding functionality is absent. **This is documentation, not an executed command.** Do not invent a `java -jar` invocation, parse format or coordinate mapping before inspecting the authorized JAR. A future local worker must use a local PDB path and remain network-disabled; do not use the PDB-ID retrieval mode.

Keep `kolaskar`, `emini`, `parker`, `chou_fasman`, `karplus_schulz`, and `ellipro` blocked on applicable rights and authorized artifacts. No replacement scale implementation or remote fallback is justified by this audit. The [NG sequence documentation](https://nextgen-tools.iedb.org/docs/tools/bcell_sequence/) remains hosted-method documentation, not proof of the standalone package's thresholds, windows, edge handling or output coordinates.

**Human action:** review the two linked license texts and ask the published `license@iedb.org` contact which additional terms apply to these exact versions and the intended local/container use. No inquiry was sent. Supply lawfully acquired packages or explicit acquisition/acceptance authorization after that review. Then inspect archive paths safely and read shipped notices/README; hash exact bytes; identify dependencies/weights and their terms; inspect real help/output; test reference fixtures with egress disabled; and prove schema/coordinate mapping before changing readiness. Restricted artifacts belong under ignored `vendor/`, not public images or source control.

## Verification and limitations

Live metadata GETs used Python `urllib.request`, system-trusted certificates and finite 40-second request timeouts. The initial `requests` certificate-chain error was resolved by using Windows system trust, not disabling certificate verification. All 21 recorded requests returned HTTP 200. Acquisition routes and archive URLs are recorded as observed links only; no HEAD/GET was sent to them.

`python scripts/audit_registry_test.py` passed all nine tests (0.118 seconds). Additional executed JSON assertions passed for 21 unique successful metadata records, SHA-256 and size fields, four public checksum manifests, HTTPS official-host scope, and absence of archive/acquisition/inference claims. These checks do not constitute inference verification. Real archive bytes, shipped README/help, dependency/model rights, standalone outputs and offline prediction remain unverified.

The requested `apply_patch` utility was unavailable on this Windows host, and deferred patch-tool discovery was unavailable. The two new assigned artifacts were created using specialized write/edit tools instead. No existing team files were overwritten.
