"""API-independent consensus and audit exports over validated coordinate contracts."""
from .core import (
    ClusterOverlap,
    ConsensusGroup,
    derive_positive_runs,
    discontinuous_overlaps,
    exact_matches,
    shared_coverage,
)
from .exports import (
    DISCLAIMER,
    PRIMARY_HEADERS,
    evidence_document,
    export_json,
    export_residue_tsv,
    export_table,
    primary_rows,
)

__all__ = [
    "ClusterOverlap", "ConsensusGroup", "derive_positive_runs", "discontinuous_overlaps",
    "exact_matches", "shared_coverage", "DISCLAIMER", "PRIMARY_HEADERS", "evidence_document",
    "export_json", "export_residue_tsv", "export_table", "primary_rows",
]
