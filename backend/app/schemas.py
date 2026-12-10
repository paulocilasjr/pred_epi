"""Strict immutable coordinate contracts and worker-result semantic validation."""
from __future__ import annotations

import math
from pathlib import PurePosixPath
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator, model_validator

AMINO_ACIDS = frozenset("ACDEFGHIKLMNPQRSTVWY")
Identifier = Annotated[str, Field(min_length=1, max_length=200)]
PositivePosition = Annotated[int, Field(ge=1)]
FiniteScore = Annotated[float, Field(allow_inf_nan=False)]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, allow_inf_nan=False)


class Residue(Contract):
    target_id: Identifier
    canonical_pos: PositivePosition
    amino_acid: str
    author_chain: str | None = None
    author_resseq: int | None = None
    insertion_code: str = ""
    observed: bool
    segment_id: Annotated[int, Field(ge=0)]
    altloc: str = ""

    @field_validator("amino_acid")
    @classmethod
    def canonical_amino_acid(cls, value: str) -> str:
        if value not in AMINO_ACIDS:
            raise ValueError("only the 20 canonical amino acids are supported")
        return value

    @field_validator("author_chain", "insertion_code", "altloc")
    @classmethod
    def single_character(cls, value: str | None) -> str | None:
        if value is not None and (len(value) > 1 or any(ord(char) < 32 for char in value)):
            raise ValueError("PDB identifiers must be zero or one printable character")
        return value


class AtomRecord(Contract):
    canonical_pos: PositivePosition
    atom_name: Annotated[str, Field(min_length=1, max_length=4)]
    residue_name: Annotated[str, Field(min_length=3, max_length=3)]
    element: Annotated[str, Field(max_length=2)]
    x: FiniteScore
    y: FiniteScore
    z: FiniteScore
    occupancy: Annotated[float, Field(ge=0, le=1)]
    bfactor: FiniteScore
    original_altloc: Annotated[str, Field(max_length=1)] = ""


class Target(Contract):
    job_id: Identifier | None = None
    target_id: Identifier
    original_record_id: Annotated[str, Field(min_length=1, max_length=1000)]
    model_id: int | None = None
    chain_id: str | None = None
    sequence: Annotated[str, Field(min_length=1, max_length=2000)]
    coordinate_basis: Literal["fasta", "seqres", "observed"]
    residue_map: tuple[Residue, ...]
    warnings: tuple[str, ...] = ()
    atom_records: tuple[AtomRecord, ...] = ()

    @model_validator(mode="after")
    def validate_mapping(self) -> Target:
        if not set(self.sequence) <= AMINO_ACIDS:
            raise ValueError("target contains unsupported amino acids")
        if len(self.residue_map) != len(self.sequence):
            raise ValueError("residue map length must equal sequence length")
        identities: set[tuple] = set()
        previous_segment = -1
        for position, (letter, residue) in enumerate(zip(self.sequence, self.residue_map), 1):
            if residue.target_id != self.target_id or residue.canonical_pos != position or residue.amino_acid != letter:
                raise ValueError("residue map must preserve target, 1-based position and amino-acid identity")
            if residue.segment_id < previous_segment:
                raise ValueError("segment identifiers must be monotonic")
            previous_segment = residue.segment_id
            if self.coordinate_basis == "fasta":
                if residue.observed or residue.author_chain is not None or residue.author_resseq is not None:
                    raise ValueError("FASTA residues cannot claim structural observations")
            elif residue.observed:
                if residue.author_chain != self.chain_id or residue.author_resseq is None:
                    raise ValueError("observed structural residue needs matching author chain and number")
                identity = (residue.author_chain, residue.author_resseq, residue.insertion_code)
                if identity in identities:
                    raise ValueError("duplicate author residue identity")
                identities.add(identity)
            elif residue.author_resseq is not None:
                raise ValueError("unobserved residues cannot invent author numbering")
        if self.coordinate_basis != "fasta" and (self.model_id is None or self.chain_id is None):
            raise ValueError("structural target requires original model and chain identity")
        for atom in self.atom_records:
            if atom.canonical_pos > len(self.sequence) or not self.residue_map[atom.canonical_pos - 1].observed:
                raise ValueError("atom must map to an observed residue")
        return self


class ResidueCall(Contract):
    method_id: Identifier
    method_version: Identifier
    target_id: Identifier
    canonical_pos: PositivePosition
    raw_score: FiniteScore | None
    positive: bool | None
    evaluated: bool
    score_type: Identifier
    threshold_config_id: Identifier

    @model_validator(mode="after")
    def missing_is_not_negative(self) -> ResidueCall:
        if not self.evaluated and (self.positive is not None or self.raw_score is not None):
            raise ValueError("unevaluated residues must have null score and call, never a negative")
        if self.positive is not None and self.raw_score is None:
            raise ValueError("a binary call requires a finite supporting score")
        return self


class Candidate(Contract):
    method_id: Identifier
    target_id: Identifier
    kind: Literal["linear", "discontinuous"]
    canonical_residue_ids: tuple[PositivePosition, ...]
    source: Literal["native_interval", "native_cluster", "derived_positive_run"]
    raw_prediction_ref: Identifier
    native_score: FiniteScore | None = None
    # Inclusive native cutoff. Lets a native interval contain residues whose strict
    # per-residue call is negative only when their score sits exactly on this boundary.
    native_boundary_score: FiniteScore | None = None

    @model_validator(mode="after")
    def validate_positions(self) -> Candidate:
        positions = self.canonical_residue_ids
        if not positions or tuple(sorted(set(positions))) != positions:
            raise ValueError("candidate residue IDs must be nonempty, sorted and unique")
        if self.kind == "linear" and positions != tuple(range(positions[0], positions[-1] + 1)):
            raise ValueError("linear candidates must be contiguous")
        if self.source == "native_cluster" and self.kind != "discontinuous":
            raise ValueError("native clusters cannot be converted to linear spans")
        if self.source in {"native_interval", "derived_positive_run"} and self.kind != "linear":
            raise ValueError("intervals and derived runs must have linear kind")
        return self


class RawFile(Contract):
    path: Identifier
    sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    size_bytes: Annotated[int, Field(ge=0)]

    @field_validator("path")
    @classmethod
    def safe_relative_path(cls, value: str) -> str:
        path = PurePosixPath(value)
        if ("\\" in value or ":" in value or "\x00" in value or path.is_absolute()
                or any(part in {"..", ".", ""} for part in value.split("/"))):
            raise ValueError("raw file must be a safe relative POSIX path")
        return value


class TargetResult(Contract):
    target_id: Identifier
    status: Literal["succeeded", "skipped", "failed"]
    residue_calls: tuple[ResidueCall, ...] = ()
    candidates: tuple[Candidate, ...] = ()
    warnings: tuple[str, ...] = ()
    failure_reason: str | None = None

    @model_validator(mode="after")
    def validate_evidence(self) -> TargetResult:
        if self.status != "succeeded":
            if not self.failure_reason or self.residue_calls or self.candidates:
                raise ValueError("failed/skipped targets require reason and cannot contain prediction evidence")
        elif self.failure_reason is not None:
            raise ValueError("successful target cannot contain a failure reason")
        positions: set[int] = set()
        for call in self.residue_calls:
            if call.target_id != self.target_id or call.canonical_pos in positions:
                raise ValueError("duplicate calls or mismatched target identity")
            positions.add(call.canonical_pos)
        for candidate in self.candidates:
            if candidate.target_id != self.target_id:
                raise ValueError("candidate target mismatch")
        return self


class ToolResult(Contract):
    schema_version: Literal[1] = 1
    job_id: Identifier
    method_id: Identifier
    status: Literal["succeeded", "failed", "skipped", "cancelled", "timed_out"]
    target_results: tuple[TargetResult, ...] = ()
    warnings: tuple[str, ...] = ()
    parameter_snapshot: dict[str, JsonValue]
    elapsed_seconds: Annotated[float, Field(ge=0, allow_inf_nan=False)]
    image_digest: str | None
    model_versions: dict[str, str]
    raw_files: tuple[RawFile, ...] = ()
    failure_reason: str | None = None

    @model_validator(mode="after")
    def validate_result(self) -> ToolResult:
        def finite_json(value: JsonValue) -> None:
            if isinstance(value, float) and not math.isfinite(value):
                raise ValueError("parameter snapshots must not contain nonfinite numbers")
            if isinstance(value, dict):
                for child in value.values():
                    finite_json(child)
            if isinstance(value, list):
                for child in value:
                    finite_json(child)
        finite_json(self.parameter_snapshot)
        if self.status == "succeeded":
            if self.failure_reason is not None or not self.target_results:
                raise ValueError("successful tool needs explicit target results and no failure reason")
            if any(target.status != "succeeded" for target in self.target_results):
                raise ValueError("successful tool result cannot contain failed or skipped targets")
        elif not self.failure_reason or any(target.status == "succeeded" for target in self.target_results):
            raise ValueError("non-success result requires reason and cannot contain successful predictions")
        target_ids = [target.target_id for target in self.target_results]
        if len(set(target_ids)) != len(target_ids):
            raise ValueError("duplicate target result")
        paths = [raw.path for raw in self.raw_files]
        if len(set(paths)) != len(paths):
            raise ValueError("duplicate artifact path")
        for target in self.target_results:
            for evidence in (*target.residue_calls, *target.candidates):
                if evidence.method_id != self.method_id:
                    raise ValueError("evidence method ID does not match tool result")
            for candidate in target.candidates:
                if candidate.raw_prediction_ref not in paths:
                    raise ValueError("candidate raw prediction reference must exist in artifact manifest")
        return self


def validate_tool_result(result: ToolResult, targets: tuple[Target, ...] | list[Target], *,
                         expected_job_id: str | None = None, expected_method_id: str | None = None,
                         require_observed: bool = False) -> ToolResult:
    """Validate worker evidence against the trusted job's immutable targets.

    JSON Schema alone cannot validate identities, evaluation masks or segment
    boundaries; invoke this after ToolResult.model_validate_json at the boundary.
    """
    if expected_job_id is not None and result.job_id != expected_job_id:
        raise ValueError("worker job ID mismatch")
    if expected_method_id is not None and result.method_id != expected_method_id:
        raise ValueError("worker method ID mismatch")
    target_map = {target.target_id: target for target in targets}
    if len(target_map) != len(targets):
        raise ValueError("duplicate trusted target ID")
    for target_result in result.target_results:
        if target_result.target_id not in target_map:
            raise ValueError("unknown target ID in worker output")
        target = target_map[target_result.target_id]
        if target.job_id is not None and target.job_id != result.job_id:
            raise ValueError("target belongs to a different job")
        calls = {call.canonical_pos: call for call in target_result.residue_calls}
        for call in calls.values():
            if call.canonical_pos > len(target.sequence):
                raise ValueError("residue call outside target coordinates")
            if require_observed and call.evaluated and not target.residue_map[call.canonical_pos - 1].observed:
                raise ValueError("structure method evaluated an unobserved residue")
        for candidate in target_result.candidates:
            if candidate.canonical_residue_ids[-1] > len(target.sequence):
                raise ValueError("candidate outside target coordinates")
            residues = [target.residue_map[position - 1] for position in candidate.canonical_residue_ids]
            if require_observed and not all(residue.observed for residue in residues):
                raise ValueError("structural candidate contains unobserved residue")
            if candidate.kind == "linear" and len({residue.segment_id for residue in residues}) != 1:
                raise ValueError("linear candidate crosses unresolved segment boundary")
            for position in candidate.canonical_residue_ids:
                call = calls.get(position)
                # Native intervals are authoritative evidence, but a negative strict call inside one is
                # accepted only exactly on the declared inclusive boundary (e.g. EpiDope's >=0.818 region
                # versus its >0.818 residue mask). Derived candidates need explicit positive calls.
                boundary_ok = (candidate.source in {"native_interval", "native_cluster"}
                               and candidate.native_boundary_score is not None
                               and call is not None and call.raw_score == candidate.native_boundary_score)
                if call is not None and (not call.evaluated or (call.positive is False and not boundary_ok)):
                    raise ValueError("candidate contradicts residue call or evaluation mask")
                if candidate.source == "derived_positive_run" and (call is None or call.positive is not True):
                    raise ValueError("derived candidate requires explicit positive calls")
    return result
