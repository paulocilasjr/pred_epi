# Security acceptance checklist

This document specifies tests and constraints. It is not evidence that any check
has passed. Record executed checks and remaining gaps in `verification.md`.

## Trust boundary

Uploaded FASTA/PDB files, headers, selected IDs, parameters, HTTP headers, raw
predictor files and queue messages are untrusted. Predictor processes are not
allowed to decide executable paths, task names, images, network targets, or where
other jobs store files. The operator-controlled registry and fixed launch table
are distinct: editing a queue payload must not enable an arbitrary executable.

## Required negative checks

| Boundary | Test | Required outcome |
| --- | --- | --- |
| Upload | Oversized streaming request, binary bytes, fake extension, malformed records | Bounded rejection; no parser hang or retained partial upload |
| Identity | Duplicate headers, repeated peptide, identical chain numbering in another model | No ambiguous target lookup or peptide-only coordinate recovery |
| Authorization | Another user's upload/job/download/artifact/cancel/delete IDs | Denial without exposing sequences or artifact paths |
| Filesystem | Absolute paths, encoded traversal, symlinks, alternate separators | Access stays within authorized job/attempt; no dereference outside root |
| Process launch | Shell metacharacters in headers, IDs and parameters | Treated as data or rejected; fixed argv and shell disabled |
| Queue | Unknown task/tool, modified model paths, stale attempt IDs | Rejected and recorded; no arbitrary dispatch or stale output commit |
| Worker output | NaN/Infinity, duplicate/conflicting calls, unknown targets, wrong amino acids | Entire invalid result rejected, not coerced into negatives |
| Worker output | Empty but valid candidates and evaluated residues | Successful empty prediction preserved |
| Cancellation | Long-running child and grandchild processes | Entire process group ends; no later completion overrides cancellation |
| Recovery | Worker killed before publication/commit; duplicate delivery | Reconciled without permanent running job or double evidence |
| Concurrent jobs | Same target headers and tool, distinct attempts | No output overwrite or shared mutable upstream working directory |
| Container filesystem | Predictor tries writing another attempt | Permission denied, not merely discouraged by path convention |
| Network | Predictor attempts DNS, direct IP and host gateway access | Outbound denied during inference |
| Browser | Header or native output contains HTML/script | Text display only; raw HTML never rendered |
| Spreadsheet | Export cell starts with formula/control characters | Export neutralizes formula interpretation without altering stored evidence |
| Retention | Running job reaches expiration or is deleted concurrently | Running data retained; deletion coordinated and authorized |

## Container isolation details

A Compose `internal` network is necessary for the broker/control plane, but is not
by itself a proof of zero outbound access by the predictor process. Check actual
routes and host-gateway behavior, and run release smoke inference with Docker
`--network none`. Do not set a service-wide proxy that forwards user inputs.

Likewise, mounting the entire jobs volume read-write into every worker does not
enforce assigned-directory writes. Path validation in trusted Python code does
not constrain a compromised or buggy native predictor subprocess. The deployment
must either enforce per-attempt filesystem access using an appropriate sandbox or
document that isolation as an unmet release gate. Do not introduce a Docker socket
to solve dynamic mounts. The broker/API control process and predictor subprocess
may need different privilege boundaries.

Keep original uploads, model caches and licensed assets read-only to inference.
Only the assigned attempt output and bounded temporary workspace should be
writable. Where supported, drop all capabilities, run non-root, set no-new-
privileges, and bound process count, CPU, RAM, disk usage and elapsed time.

## Scope of release claims

One passing network-disabled smoke test proves that fixture worked offline. It
does not prove every deployment route is closed, every model length is supported,
or a license covers future distribution. Test and report those separately.
Database ownership checks do not turn a localhost single-user deployment into a
reviewed public multi-user service. Do not publish the application externally
without the corresponding authentication, transport and authorization review.

## Measured sandbox capabilities (2026-12-07)

The native Celery bridge currently fails closed. A non-root container test found
`unshare --user --map-root-user --mount --pid --fork --net true` denied with
`Operation not permitted`; bubblewrap was absent. These checks establish that the
tested namespace route is unavailable, not that all isolation is impossible.

A separate read-only ABI probe in `pred-epi-backend:local`, with uid 10001,
capabilities dropped, no-new-privileges, read-only root and network none, returned
Landlock ABI **7** on x86-64 (syscall 444, VERSION flag, errno zero). An enforced
Landlock filesystem policy combined with a verified network/process boundary may
be a future implementation route. No such production sandbox has been implemented
or verified here. ABI availability alone must not enable predictor execution.
