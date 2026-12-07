# ScanNet epitope mode (blocked)

No executable adapter is enabled. The shared runner returns a failed ToolResult
with the registry blocker; it never returns synthetic predictions or empty success.

Official source: https://github.com/jertubiana/ScanNet

Status: `needs_threshold`

Epitope/noMSA mode verified. Chimera visualization levels [0.05,...,0.35] are not a unique binary decision rule. Model/runtime/weight terms not tested.

Remediation: Human: approve documented epitope classification policy. Audit PAI_noMSA checkpoint terms and isolate legacy TensorFlow/Keras before offline inference.

No local inference was executed for this method. See `registry/tools.yaml` for
the current authoritative status; raw acquisition and source audit are not smoke evidence.
