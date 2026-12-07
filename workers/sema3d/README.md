# SEMA-3D (blocked)

No executable adapter is enabled. The shared runner returns a failed ToolResult
with the registry blocker; it never returns synthetic predictions or empty success.

Official source: https://github.com/AIRI-Institute/SEMAi

Status: `needs_threshold`

Pinned README identifies SEMA 2.0 and notebook entrypoints; scores are log-scaled expected contacts, with no binary cutoff verified. External weights and their terms remain unverified.

Remediation: Human: approve scientifically justified threshold policy and weight terms. Inspect notebooks, prefetch five checkpoints per mode and base models, test isolated runtime offline.

No local inference was executed for this method. See `registry/tools.yaml` for
the current authoritative status; raw acquisition and source audit are not smoke evidence.
