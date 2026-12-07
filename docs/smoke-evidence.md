# Offline inference release evidence

`scripts/release_audit.py` is an independent integrity guard, not an inference
implementation. It never enables a tool or modifies registry readiness.

Pass one or more `--evidence /private/path/smoke.json` arguments and optionally
`--registry registry/tools.yaml`. The current registry uses JSON-compatible YAML.
The guard fails when no inference evidence is supplied, even if every tool is
honestly disabled. Passing platform unit tests does not satisfy this gate.

Each manifest is a JSON object containing:

- `method_id`, `device`, `tested_at`, `license_reference`, `threshold_reference`.
- `network_mode`: exactly `none`; `exit_code`: integer zero.
- `schema_validated`, `coordinates_validated`, `repeat_identity_verified`: true
  only after those checks actually execute successfully.
- `revision`: full source commit or `archive-sha256:` followed by the checksum of
  the exact authorized standalone archive; never invent a commit for a JAR or
  licensed distribution. `image_digest`: immutable `sha256:` image
  identity; `model_hashes`: name-to-SHA-256 map, empty for weightless tools.
- `config_sha256`, `fixture_sha256`: hashes of the actual configuration and input.
- `command`: exact executed argument array, not a shell command string.
- `elapsed_seconds`, `peak_memory_bytes`: actual finite nonnegative measurements.
- `files`: relative POSIX file paths mapped to SHA-256 checksums, rooted at the
  manifest directory. Symlinks, absolute paths and traversal are rejected.
- `stdout_ref`, `stderr_ref`, `normalized_ref`, `repeat_normalized_ref`, and
  `container_inspect_ref`: entries in `files`. Capture the actual container
  inspect output before removing the offline smoke container.

The container inspect file must show one exited container, exit code zero,
`OOMKilled=false`, and `HostConfig.NetworkMode=none`. Merely writing `network_mode`
in the manifest does not satisfy the check.

Ready registry entries must match the validated manifest's source revision,
image identity and model hashes. They must retain threshold/license references
and a smoke-test record. Enabled-but-blocked rows and duplicate IDs fail.

This guard checks integrity and consistency, not truthfulness of operator claims,
license validity, or biological correctness. Review captured logs and container
configuration, run the schema/coordinate validators and compare candidate
identities independently. Keep licensed or private evidence outside git. The
synthetic evidence unit tests intentionally do not represent any real predictor.
