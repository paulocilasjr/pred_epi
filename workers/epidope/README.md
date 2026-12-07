# EpiDope preparation (not ready)

Source revision: `820e4bc90e533d6ab656f33375aa34eb81ccca8b` from
`rnajena/EpiDope`. Acquired and verified 28 files under ignored
`vendor/epidope/`. The repository source is MIT; retain the supplied notice.

The GitHub archive contains **11 Git LFS pointers, not weight tensors**. The
acquisition manifest explicitly lists every pointer, upstream SHA-256, and size.
The ELMo tensor is 374,434,776 bytes with upstream hash
`ea8f985ea8869df7dbe3d1d9e6738acf03c3600ef110ef3eac9c8bf96a48bd48`;
ten EpiDope fold tensors are 253,592 bytes each. These have not been downloaded.
Clarify the pretrained ELMo model provenance/terms and fetch actual public LFS
objects through the official repository before any model readiness claim.

The inspected console entrypoint is `epidope.cli:cli`:

```text
epidope -i /input/sequence.fasta -o /output -t 0.818 -p 1
```

`epidope2.py` uses `score > threshold` for the residue mask, but `score >=
threshold` with minimum length 9 for native regions. Preserve both distinct
outputs; this is not grounds to invent a new decision boundary.

The pinned `epidope.yml` specifies Python 3.6.11, TensorFlow 1.13.1, Keras 2.3.1,
PyTorch 0.4.1, allennlp 0.7.2 and CUDA 9.0, along with numerous historical pinned
packages. Do not install these into the modern platform environment.

## Adapter and verification

`adapter.py` reads the actual tab-delimited `predicted_epitopes.csv` and
`epidope/target_N.csv` outputs. It preserves one-based inclusive native intervals
and native mean scores, checks immutable amino acids and coordinates, and rejects
truncation, nonfinite scores, duplicate/missing regions and segment crossings.
It does not substitute the sliced FAA output or derive candidates from the strict
residue mask. Header-only native output is a valid empty prediction when all
residue scores are present and no native run reaches nine residues.

`invoke.py` is a Python-3.6-compatible fixed local command bridge, with no backend
or modern ML dependency. It checks source hashes, all eleven model hashes and
legacy dependency versions, runs `epidope -i /attempt/input.fasta -o /attempt/raw
-t 0.818 -p 1`, then writes `epidope-output.json` only after successful execution
and output validation. The caller must provide supervision and sandbox limits.
This preparation is deliberately not connected to shared dispatch.

Executed verification: **37 tests passed** in the existing platform test image,
with network disabled and a 512 MiB/one-CPU limit. Tests include exact-threshold,
minimum-length, terminal/multiple intervals, malformed outputs, empty success,
fixed-command failure handling, and authentic hash-checked upstream serialization
on synthetic scores. These are parser/protocol tests, **not inference evidence**.
The initial host test failed because host Python lacks Pydantic; no ML packages
were installed into it. Exact command/results are in `qualification.json`.

## Runtime acquisition findings and remaining gates

The pinned README explicitly names `flomock/epidope:v0.3`. Registry manifest and
configuration retrieval succeeded on 2026-12-07, resolving the Linux/amd64 image:

```text
flomock/epidope@sha256:e16bf5aa36c69387e7f7718166852952508eea02f4461674e52666fe71457fb8
```

Its configuration has `ENTRYPOINT ["epidope"]`, was created on 2021-07-20, and
records `mamba install -y python=3.6 $TOOL=$VERSION` with `TOOL=epidope` and
`VERSION=0.3`. This establishes official-image provenance, **not** parity with
our pinned source or a resolved dependency/model license inventory. Its largest
compressed layer alone is 3,788,191,754 bytes. Layers were not pulled or run.

The scoped `Dockerfile` is an **unbuilt qualification scaffold**, pinned to that
verified image digest; its build-time gate refuses source/model/version drift.
It is not an operational runtime or readiness claim. No speculative conda solve
or replacement modern framework was introduced.

Remaining blockers:

- Pretrained ELMo provenance and third-party model terms remain unresolved. The
  inspected MIT root license and conda metadata do not establish those terms.
  No LFS tensor download or inherited model-layer pull was performed.
- Image-installed source/model parity and exact dependency versions are unknown.
  After terms are cleared, acquire official assets, verify every hash and inspect
  the image inventory before using this scaffold.
- Upstream requests 8 GB available RAM; Docker reports 8,015,708,160 bytes total.
  Another predictor was running with a 5 GiB cap during inspection. No concurrent
  heavy build/inference was started. Arrange a serialized trial with headroom.
- The current shared validator rejects native candidates containing a False
  residue call. EpiDope's exact `0.818` legitimately belongs to a native region
  while remaining False in the strict residue mask. Shared validation must
  preserve that distinction before dispatch integration; changing the operator
  or dropping the native interval is not acceptable. Shared files were not edited.
- No real offline inference, repeatability or memory measurement has passed.
  Registry readiness remains disabled. Full evidence and remediation are recorded
  in `qualification.json`.
