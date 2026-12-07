# Coordinate and evidence contract

The original upload remains unchanged and SHA-256 identified. Independent internal target IDs distinguish records even when peptide sequences repeat. FASTA headers must be unique; supported amino acids are validated rather than silently replaced. The global operational ceilings are 10 MiB, 20 targets/chains and 2,000 residues per target; each qualified predictor can impose stricter limits.

Canonical residue positions are 1-based within an immutable target. PDB targets additionally preserve original model, chain, author residue number (including negative values), insertion code, observation state and segment identity. Canonical positions are not author numbering. A missing score or unobserved coordinate is not a negative prediction.

PDB parsing uses Biopython plus explicit loss checks. SEQRES is accepted only with an unambiguous exact order-preserving observed-residue mapping; otherwise observed sequence is explicitly labeled. Noncanonical/modified residues are rejected rather than inferred. Gaps and segment boundaries prevent unsupported continuous intervals. Per-tool translation maps must be used with amino-acid identity verification; a peptide-string search is not a coordinate mapping.

The UI requires explicit antigen-chain selection and displays model, sequence basis, source hash and full residue map. Structural provenance is user-declared (experimental, AlphaFold or unknown); unknown provenance is not silently treated as experimental or pLDDT. Default structural context is single-chain. Detailed authoritative mapping is included in audit JSON and residue TSV.

Exact consensus keys are target ID, region kind and the complete sorted canonical residue set. Method IDs are deduplicated; families are reported separately rather than counted as additional independent votes. Native intervals and discontinuous sets stay native; discontinuous clusters are never displayed as a min/max peptide span. Derived positive runs are labeled derived regions.

Shared coverage is a distinct derived-overlap view split at supporting-method-set changes and segment boundaries. Pairwise discontinuous intersections/Jaccard are separate evidence. Both primary tables have only `Epitope Candidate` and `Software Matching the Candidate`. Neither support counts nor averaged raw scores are calibrated confidence. Empty successful results and zero successful predictors are distinct states.

`contracts/tool-result.schema.json`, strict backend models and semantic validators define the executable boundary. Synthetic unit fixtures establish coordinate/consensus behavior only. Each real adapter must independently prove mapping, threshold behavior and offline repeatability before registry readiness can be granted.
