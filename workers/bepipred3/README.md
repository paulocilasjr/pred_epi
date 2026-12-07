# BepiPred-3 preparation (not ready)

Source revision: `98bedf2471e04766c981585180c20da7961c6804` from
`UberClifford/BepiPred-3.0`. Acquired 93 source/asset files, verified each hash
against an acquisition manifest and checked the audited source pins. Full assets
and hashes are ignored under `vendor/bepipred3/`.

The root README permits code and data use by academic groups for noncommercial
purposes and requires a separate for-profit license. The nested BP3 MIT license
does not override that scope. Both BP3 fold ensembles were acquired and hashed.
External ESM-2 and contact-regression tensors were subsequently acquired on
2026-12-07 and hash-locked in `vendor/bepipred3/models/acquisition.json`.
The official facebook model card explicitly declares MIT. Local noncommercial
qualification license review is recorded in `qualification-license-review.json`;
redistribution clearance is deliberately not claimed.

Inspected command (not yet executed):

```text
python bepipred3_CLI.py -i /input/sequence.fasta -o /output -pred vt_pred -t 0.1512 -esm_dir /output/esm_encodings
```

The source uses `>=` for this probability threshold. Do not conflate the rolling
mean score with this raw probability decision. It exposes a local-model argument
on `bp3.bepipred3.Antigens`, but the root CLI only documents it as a commented
example, not a command-line flag. Use the inspected Python API or prepopulated
PyTorch cache; never invent a `--model` CLI option. Upstream's default path can
fetch ESM-2 automatically, so offline smoke must use `--network none`.

Executed successfully on 2026-12-07:

```text
python workers/resolve_dependencies.py bepipred3
```

The initial binary dependency resolution under Python 3.10 exited zero after
76.61 seconds but omitted torch. The complete CPU resolution subsequently passed
in 325.875 seconds with a 2 GiB/2 CPU cap after supplying the exported trusted CA
bundle. All 21 exact wheels were acquired, checksum-verified, and their embedded
notices retained in `vendor/bepipred3/wheels/license-review.json`. A second hash
lock supplies Pydantic schemas without changing upstream typing-extensions.
Dependencies include BSD/MIT/Apache/PSF licenses and bundled GPL/LGPL/runtime
exception notices; those are retained and not mislabeled as uniformly MIT.
Local execution was reviewed separately from redistribution obligations.

The first complete no-network image build succeeded with immutable ID
`sha256:fc410ef902d0d63ca5b15ae13b8b549cf12317da67c9193bff47152119a01f3e`.
The actual upstream 260-residue fixture was run in a nonroot network-none
container capped at 5 GiB and 2 CPUs. It failed after 163.95 seconds with
`Unsupported global: GLOBAL argparse.Namespace` under PyTorch 2.10 weights-only
checkpoint loading; raw logs and failed result are retained in
`vendor/bepipred3/offline-smoke-1`. The bridge now allowlists only the inert
`argparse.Namespace` metadata class, keeping weights-only loading enabled.
The rebuilt image is
`sha256:f61d42742cd1e0abd65f4ac3313078ce5fc33e525c08bf042a8bbf93900258b3`.
Its actual offline retry passed the metadata gate but failed inside
`torch.serialization` storage loading with `OSError: [Errno 12] Cannot allocate
memory`. Evidence is retained in `vendor/bepipred3/offline-smoke-2`:
638.84195 seconds wall time, cgroup peak 1,628,360,704 bytes, container exit 1,
`OOMKilled=false`, and `NetworkMode=none`. This is an allocation failure, NOT
proof that the configured 5 GiB cgroup limit was exhausted. Host-wide pressure
and loader memory requirements remain unresolved. No host settings were changed
and no sibling containers were stopped. Retry on a quiet adequately provisioned
host, preserving the same immutable source/model identities and safety gates.
No successful inference or repeat-identity evidence exists; keep disabled.

## Worker implementation and continuing bootstrap

`workers/bepipred3/invoke.py` calls the inspected local-checkpoint Python API;
`adapter.py` consumes the exact upstream raw CSV, verifies accession/amino-acid
identity and complete lengths, preserves unsmoothed scores, and splits derived
positive runs at immutable segment boundaries. Truncated results are failures.
The raw rolling scores remain in the unchanged CSV, not the binary decision.

`workers/runner.py` accepts only the documented JSON fields and fixed dispatch.
Production calls require registry readiness. Qualification calls bypass only that
circular smoke prerequisite, never source/model hashes or code/weights/dependency
license approvals. The immutable image ID and installed checksum map are supplied
in read-only `/models/runtime.json`; source lives in `/opt/predictor` and only the
single `/attempt` mount is writable. Model approval is not taken from job input.

`python scripts/smoke.py --request <request.json> --image sha256:<image-id>
--models <private-model-directory> --output <new-evidence-directory>` launches
non-root, network-none, read-only-root, CPU/memory-bounded containers twice. It
retains logs/inspect results, measures cgroup-v2 memory peak, executes semantic
validation and compares candidate identities before emitting release evidence.
No args intentionally fails with an explicit missing-runtime release blocker.

On 2026-12-07, the official model card at
`https://huggingface.co/facebook/esm2_t33_650M_UR50D/raw/main/README.md` explicitly
declares `license: mit`. The original 2,604,537,549-byte checkpoint endpoint was
reachable with HTTP 200. `workers/acquire_esm2.py` uses verified TLS and records
actual model/card hashes; it does not substitute Hugging Face-format weights.
`workers/export_trust.py` exports public Windows root certificates for disposable
build mounts only. `resolve_dependencies.py --ca-bundle ... --cpu-torch` resolves
the omitted torch runtime without disabling TLS or changing host trust.
`prefetch_wheels.py` verifies resolver hashes and retains wheel license notices
for review; no package is approved simply because it was downloaded.
