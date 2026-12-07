"""Deterministic synthetic cross-checks, never upstream predictor fixtures."""

from collections import defaultdict
import random

from app.consensus import exact_matches, shared_coverage
from app.schemas import Candidate, Residue, Target


def target(identifier="record"):
    return Target(
        target_id=identifier, original_record_id="repeated peptide",
        sequence="ACDEFGHIKL" * 3, coordinate_basis="fasta",
        residue_map=tuple(Residue(
            target_id=identifier, canonical_pos=position,
            amino_acid=("ACDEFGHIKL" * 3)[position - 1],
            observed=False, segment_id=(position - 1) // 10,
        ) for position in range(1, 31)),
    )


def candidate(method, start, end, identifier="record"):
    return Candidate(
        method_id=method, target_id=identifier, kind="linear",
        canonical_residue_ids=tuple(range(start, end + 1)),
        source="native_interval", raw_prediction_ref=f"{method}.csv",
    )


def key(group):
    return group.target_id, group.kind, group.canonical_residue_ids


def test_randomized_exact_matches_reference_and_input_order():
    randomizer = random.Random(20261207)
    targets = [target("chainA"), target("chainB")]
    for _ in range(50):
        inputs = []
        reference = defaultdict(set)
        for _ in range(40):
            offset = 10 * randomizer.randrange(3)
            start = offset + randomizer.randint(1, 10)
            end = randomizer.randint(start, offset + 10)
            method = randomizer.choice(["A", "B", "C"])
            identifier = randomizer.choice(["chainA", "chainB"])
            item = candidate(method, start, end, identifier)
            inputs.append(item)
            reference[(identifier, "linear", item.canonical_residue_ids)].add(method)
        inputs.extend(inputs[:5])
        first = exact_matches(inputs, targets)
        assert {key(group): set(group.method_ids) for group in first} == dict(reference)
        assert all(group.support_count == len(set(group.method_ids)) for group in first)
        randomizer.shuffle(inputs)
        assert first == exact_matches(inputs, targets)


def test_randomized_coverage_matches_independent_position_grid():
    randomizer = random.Random(73)
    specimen = target()
    for _ in range(75):
        inputs = []
        expected = {position: set() for position in range(1, 31)}
        for _ in range(25):
            offset = 10 * randomizer.randrange(3)
            start = offset + randomizer.randint(1, 10)
            end = randomizer.randint(start, offset + 10)
            method = randomizer.choice(["A", "B", "C", "D"])
            inputs.append(candidate(method, start, end))
            for position in range(start, end + 1):
                expected[position].add(method)
        actual = {}
        groups = shared_coverage(inputs, [specimen])
        for group in groups:
            assert len({specimen.residue_map[position - 1].segment_id
                        for position in group.canonical_residue_ids}) == 1
            for position in group.canonical_residue_ids:
                assert position not in actual
                actual[position] = set(group.method_ids)
            assert set(group.exact_method_ids) == {
                item.method_id for item in inputs
                if item.canonical_residue_ids == group.canonical_residue_ids
            }
        assert actual == {position: methods for position, methods in expected.items() if methods}
        randomizer.shuffle(inputs)
        assert groups == shared_coverage(inputs, [specimen])


def test_repeated_peptide_has_distinct_coordinate_identity():
    specimen = target()
    groups = exact_matches([candidate("A", 1, 4), candidate("B", 11, 14)], [specimen])
    assert len(groups) == 2
    assert [group.support_count for group in groups] == [1, 1]
    assert specimen.sequence[0:4] == specimen.sequence[10:14]


def test_linear_and_discontinuous_same_set_do_not_vote_together():
    specimen = target()
    linear = candidate("A", 1, 3)
    cluster = Candidate(
        method_id="B", target_id="record", kind="discontinuous",
        canonical_residue_ids=(1, 2, 3), source="native_cluster",
        raw_prediction_ref="clusters.json",
    )
    assert len(exact_matches([linear, cluster], [specimen])) == 2
    overlap = shared_coverage([linear, cluster], [specimen])
    assert len(overlap) == 1
    assert overlap[0].method_ids == ("A",)
