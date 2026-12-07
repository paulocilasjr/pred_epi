"""Coordinate-aware agreement; support is a count, never a probability."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from itertools import combinations
from typing import Literal

from app.schemas import Candidate, Contract, ResidueCall, Target


class ConsensusGroup(Contract):
    target_id: str
    kind: Literal["linear", "discontinuous"]
    canonical_residue_ids: tuple[int, ...]
    method_ids: tuple[str, ...]
    support_count: int
    view: Literal["exact", "shared_coverage"]
    exact_method_ids: tuple[str, ...]
    evidence: tuple[Candidate, ...]


class ClusterOverlap(Contract):
    target_id: str
    left: ConsensusGroup
    right: ConsensusGroup
    intersection: tuple[int, ...]
    union: tuple[int, ...]
    jaccard: float


def target_index(targets: Iterable[Target]) -> dict[str, Target]:
    indexed: dict[str, Target] = {}
    for target in targets:
        if target.target_id in indexed:
            raise ValueError("duplicate trusted target ID")
        indexed[target.target_id] = target
    return indexed


def _validated(candidates: Iterable[Candidate], targets: Iterable[Target]):
    indexed = target_index(targets)
    evidence = tuple(candidates)
    for candidate in evidence:
        if candidate.target_id not in indexed:
            raise ValueError("unknown candidate target")
        target = indexed[candidate.target_id]
        if candidate.canonical_residue_ids[-1] > len(target.sequence):
            raise ValueError("candidate outside target coordinates")
        if candidate.kind == "linear" and len({
            target.residue_map[position - 1].segment_id
            for position in candidate.canonical_residue_ids
        }) != 1:
            raise ValueError("linear candidate crosses segment boundary")
    return evidence, indexed


def _evidence_key(candidate: Candidate):
    return (candidate.method_id, candidate.target_id, candidate.kind,
            candidate.canonical_residue_ids, candidate.source,
            candidate.raw_prediction_ref, candidate.native_score is None,
            candidate.native_score if candidate.native_score is not None else 0.0)


def _make_group(target_id, kind, positions, evidence, view):
    originals = tuple(sorted(evidence, key=_evidence_key))
    methods = tuple(sorted({candidate.method_id for candidate in originals}))
    exact_methods = tuple(sorted({candidate.method_id for candidate in originals
                                 if candidate.canonical_residue_ids == positions}))
    return ConsensusGroup(target_id=target_id, kind=kind, canonical_residue_ids=positions,
                          method_ids=methods, support_count=len(methods), view=view,
                          exact_method_ids=exact_methods, evidence=originals)


def _filtered_sorted(groups, min_support, target_id):
    if isinstance(min_support, bool) or not isinstance(min_support, int) or min_support < 1:
        raise ValueError("min_support must be a positive integer")
    return sorted((group for group in groups if group.support_count >= min_support
                   and (target_id is None or group.target_id == target_id)),
                  key=lambda group: (-group.support_count, group.target_id,
                                     group.canonical_residue_ids, group.kind))


def exact_matches(candidates: Iterable[Candidate], targets: Iterable[Target], *,
                  min_support: int = 1, target_id: str | None = None) -> list[ConsensusGroup]:
    """Keep every native interval/cluster identity, including singleton support."""
    evidence, _ = _validated(candidates, targets)
    grouped: dict[tuple, list[Candidate]] = defaultdict(list)
    for candidate in evidence:
        grouped[(candidate.target_id, candidate.kind, candidate.canonical_residue_ids)].append(candidate)
    groups = [_make_group(*key, originals, "exact") for key, originals in grouped.items()]
    return _filtered_sorted(groups, min_support, target_id)


def shared_coverage(candidates: Iterable[Candidate], targets: Iterable[Target], *,
                    min_support: int = 1, target_id: str | None = None) -> list[ConsensusGroup]:
    """Derived linear overlaps; never fill a discontinuous cluster's gaps."""
    evidence, indexed = _validated(candidates, targets)
    coverage: dict[str, dict[int, list[int]]] = defaultdict(lambda: defaultdict(list))
    for evidence_id, candidate in enumerate(evidence):
        if candidate.kind == "linear":
            for position in candidate.canonical_residue_ids:
                coverage[candidate.target_id][position].append(evidence_id)
    groups = []
    for current_target, by_position in coverage.items():
        positions: list[int] = []
        evidence_ids: set[int] = set()
        previous_methods = None
        previous_segment = None
        for position in sorted(by_position):
            current_ids = by_position[position]
            methods = frozenset(evidence[index].method_id for index in current_ids)
            segment = indexed[current_target].residue_map[position - 1].segment_id
            if positions and (position != positions[-1] + 1 or methods != previous_methods
                              or segment != previous_segment):
                groups.append(_make_group(current_target, "linear", tuple(positions),
                                          (evidence[index] for index in evidence_ids), "shared_coverage"))
                positions = []
                evidence_ids = set()
            positions.append(position)
            evidence_ids.update(current_ids)
            previous_methods, previous_segment = methods, segment
        if positions:
            groups.append(_make_group(current_target, "linear", tuple(positions),
                                      (evidence[index] for index in evidence_ids), "shared_coverage"))
    return _filtered_sorted(groups, min_support, target_id)


def discontinuous_overlaps(candidates: Iterable[Candidate], targets: Iterable[Target]) -> list[ClusterOverlap]:
    """Compare distinct cluster sets within a target, independently of linear coverage."""
    groups = [group for group in exact_matches(candidates, targets) if group.kind == "discontinuous"]
    overlaps = []
    for left, right in combinations(groups, 2):
        if left.target_id != right.target_id:
            continue
        left_set, right_set = set(left.canonical_residue_ids), set(right.canonical_residue_ids)
        intersection, union = tuple(sorted(left_set & right_set)), tuple(sorted(left_set | right_set))
        overlaps.append(ClusterOverlap(target_id=left.target_id, left=left, right=right,
                                       intersection=intersection, union=union,
                                       jaccard=len(intersection) / len(union)))
    return overlaps


def derive_positive_runs(calls: Iterable[ResidueCall], targets: Iterable[Target], *,
                         supported_methods: Iterable[str],
                         raw_prediction_refs: Mapping[str, str]) -> list[Candidate]:
    """Opt-in only: caller must establish documented residue-call semantics first.

    Missing, unevaluated, negative, and undecided positions all break a run.
    Native intervals are deliberately not accepted by this conversion helper.
    """
    indexed = target_index(targets)
    supported = set(supported_methods)
    by_method_target: dict[tuple[str, str], list[ResidueCall]] = defaultdict(list)
    seen = set()
    for call in calls:
        if call.target_id not in indexed or call.canonical_pos > len(indexed[call.target_id].sequence):
            raise ValueError("residue call outside trusted target")
        key = (call.method_id, call.target_id, call.canonical_pos)
        if key in seen:
            raise ValueError("duplicate residue call")
        seen.add(key)
        if call.method_id not in supported:
            raise ValueError("method lacks documented positive-run interpretation")
        if call.method_id not in raw_prediction_refs:
            raise ValueError("positive runs require a raw prediction reference")
        by_method_target[(call.method_id, call.target_id)].append(call)
    derived = []
    for (method_id, target_id), method_calls in sorted(by_method_target.items()):
        runs: list[list[int]] = []
        for call in sorted(method_calls, key=lambda item: item.canonical_pos):
            if not call.evaluated or call.positive is not True:
                continue
            position = call.canonical_pos
            residues = indexed[target_id].residue_map
            if (not runs or position != runs[-1][-1] + 1
                    or residues[position - 1].segment_id != residues[runs[-1][-1] - 1].segment_id):
                runs.append([])
            runs[-1].append(position)
        for run in runs:
            derived.append(Candidate(method_id=method_id, target_id=target_id, kind="linear",
                                     canonical_residue_ids=tuple(run), source="derived_positive_run",
                                     raw_prediction_ref=raw_prediction_refs[method_id]))
    return derived
