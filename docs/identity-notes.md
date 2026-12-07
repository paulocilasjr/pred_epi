# Stable target identity

`parse_upload` assigns `t_<SHA-256 of original upload bytes>_<1-based target index>`
to each validated target and its residues. Repeating the identical fixture yields
the same target IDs and candidate keys; changing the filename does not change
them. Changing bytes, including headers or whitespace, changes the upload digest.
This is exact-input identity, not a claim of sequence equivalence.

Within a multi-FASTA or multichain/multimodel PDB, the target index separates
records even when sequences or author residue numbers coincide. The same target
may occur in separate jobs: aggregation must remain job-scoped, and input/job
ownership checks must use persisted upload/job IDs, not possession of a target
hash. These hashes are not authentication tokens. Do not log them alongside user
sequences or expose another user's data through content-addressed lookup.

Original upload bytes remain unchanged. Full FASTA headers after `>` are retained,
including surrounding spaces; duplicate detection compares stripped full headers
to reject whitespace-only ambiguity. Lowercase residue letters are normalized to
uppercase with an explicit upload warning. Unsupported residues, gaps, digits or
embedded sequence whitespace are not removed or replaced.

Immutable PDB mappings retain model/chain identity, author numbers, insertion
codes, observation state and segment boundaries. Canonical position is not an
author residue number. An observed-sequence fallback does not permit a continuous
candidate across a missing-coordinate gap. Native discontinuous residue sets are
never converted to a peptide span.

Regression coverage is in `tests/unit/test_normalization_identity.py`; randomized
aggregation identity checks are in `tests/unit/test_consensus_properties.py`.
These are synthetic platform tests, not experimental validation.
