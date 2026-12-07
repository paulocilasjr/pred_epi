# DiscoTope-3 preparation (not ready)

Source revision: `35d9f2e55f97eaba2a7acefbc394db58fb9670bc` from
`Magnushhoie/DiscoTope-3.0`. Public source acquisition and all 47 file hashes
verified. Local ignored assets and full hash manifest are under
`vendor/discotope3/`; upstream notices are retained unchanged.

The root license is CC BY-NC 4.0. Keep use noncommercial and retain attribution.
The source header for the vendored ESM code identifies MIT. The upstream ESM
README expressly licenses source code MIT but does not separately clarify the
external ESM-IF checkpoint terms; checkpoint/dependency clearance remains open.
Do not interpret public download availability as redistribution clearance.

Inspected local command (not yet executed):

```text
python discotope3/main.py --pdb_or_zip_file /input/selected-chain.pdb --struc_type solved --out_dir /output --models_dir /models --cpu_only
```

`main.py` requires exactly 100 `XGB_*_of_*.json` files. The acquired `models.zip`
is SHA-256 `fa627cd66cb9d3fc7892eabd5962b324ffbfa3b68a54718aae34cc3e839b4f4d`.
GAM calibration pickles were also acquired and hashed. Extraction, external
ESM-IF1 acquisition, and safe trusted-checkpoint loading remain downstream work.
`make_dataset.py` calls `esm_if1_gvp4_t16_142M_UR50()` through the vendored
ESM loader, which uses the PyTorch hub cache and can download on cache misses.
Prefetch only at bootstrap and enforce network-none inference.
The calibrated decision is `calibrated_score >= 0.90`, not raw score >= 0.90.

Executed dependency attempt:

```text
python workers/resolve_dependencies.py discotope3
```

On 2026-12-07 this exited 1 after 29.485 seconds. The disposable Linux container
was capped at 2 GiB RAM and 2 CPUs (host Docker memory 8,015,708,160 bytes).
Exact stderr: `SSLCertVerificationError: self-signed certificate in certificate
chain` for `https://download.pytorch.org/whl/cpu/torch/`, followed by
`No matching distribution found for torch==2.10.0+cpu`. This is a trust-store
failure, not evidence that the wheel does not exist. A Netskope root certificate
is present in the Windows LocalMachine root store; explicitly supply the trusted
corporate CA to the disposable build environment and retry. TLS verification was
not disabled. Logs and command are under `vendor/discotope3/dependency-resolution/`.

## Adapter and bounded runtime follow-up (2026-12-07)

`adapter.py` validates the existing platform's single-chain PDB and translation,
including original model/chain/author residue identity, insertion codes, amino
acids and complete N/CA/C backbones. Origin must be explicitly `solved` or
`alphafold`; AlphaFold B-factors must be valid pLDDT values. Every observed
residue must appear exactly once in the CSV; absent SEQRES residues retain
`evaluated=false`, null score and null decision. No structural clusters are
invented from residue scores. The bridge can call:

```python
normalize(csv_path, target, tool_input, structure_origin, expected_pdb="selected_A")
```

This returns a `TargetResult`-compatible dictionary. `upstream_command()` returns
the inspected local CPU command, without remote-fetch or multichain options.
The adapter does not launch processes or establish production bridge readiness.

Source `discotope3/main.py:465` computes the native epitope flag **before**
formatting calibrated scores to five decimals at lines 468-470. The adapter
preserves that flag at the rounding boundary and rejects contradictions outside
the half-unit rounding tolerance. Calibrated scores are not probabilities;
values outside [0,1] are legitimate. Raw probabilities remain in the original CSV.

Executed verification:

```text
docker run --rm --network none --memory 512m --cpus 1 \
  --mount type=bind,source=<repo>,target=/workspace,readonly --workdir /workspace \
  --entrypoint python pred-epi-platform-test:latest \
  -m pytest tests/integration/test_discotope_adapter.py -q -p no:cacheprovider
# 19 passed in 11.36s (synthetic adapter tests, NOT inference)
docker build --check --file workers/discotope3/Dockerfile .
# Check complete, no warnings found (NOT a full image build)
```

Host pytest could not collect because host Python lacks `pydantic`; the actual
project dependency image passed. No host dependency installation was required.

The CA-enabled retry of `workers/resolve_dependencies.py discotope3 --ca-bundle
vendor/trusted-roots.pem` passed TLS verification and resolved CPU torch wheel
metadata, but the enclosing command timed out after 600 seconds. Its final log
was `Downloading nvidia_nccl_cu12-2.32.7-...whl (336.6 MB)`, introduced by the
standard XGBoost package, not CPU torch. The owned disposable container was
explicitly stopped. The script's old `execution.json` predates this retry and
must not be interpreted as its result; the overwritten stdout log records it.
A separate bounded dry-run verified `xgboost-cpu==3.1.2` (5.3 MB) is obtainable
with TLS verification enabled. The qualification Dockerfile uses that CPU-only
distribution. Full installation, transitive lock generation and inference remain
unexecuted; Dockerfile validation alone does not establish compatibility.

Official ESM source was rechecked via GitHub API at revision
`2b369911bb5b4b0dda914521b9475cad1656b2ac`. Its root LICENSE is MIT, while the README
license paragraph explicitly says **source code**; the distinct external
`esm_if1_gvp4_t16_142M_UR50.pt` checkpoint's license was not separately verified.
No checkpoint was downloaded or deserialized on that assumption. Obtain a
model-specific license clarification/approval before prefetching, hashing and
mounting the checkpoint at `/models/torch/hub/checkpoints/`. The loader uses
PyTorch deserialization; trusted-checkpoint loading under torch 2.10 remains a
runtime gate and must not be globally relaxed for uploaded files.

After clearance, build with an enterprise-CA BuildKit secret; never bake that
trust file into the image. Extract the verified XGBoost archive to a model mount,
retain GAM files and record individual hashes. Run the image only with
`--network none`, a read-only model mount, non-root user and resource limits.
The dedicated Dockerfile is qualification-only, not wired into the bridge.

No inference, full image build, measured predictor peak memory, or readiness
claim. Upstream recommends 16 GB RAM; assess a small upstream fixture under a
strict limit rather than promising this host can run unrestricted structures.
Checkpoint terms, dependency installation/locks, real offline smoke, repeatability
and production bridge network isolation must all pass before readiness.
