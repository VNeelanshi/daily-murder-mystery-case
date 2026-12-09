from __future__ import annotations

import random
from collections import Counter

import pytest

from dailycase.clues import (
    At,
    Carries,
    Clue,
    Count,
    NotCarries,
    enumerate_true_clues,
)
from dailycase.schema import Crime, default_entities
from dailycase.solver import entails_culprit, possible_culprits, satisfiable_with_world
from dailycase.world import generate_world
from helpers import CLUE_TYPES, random_clue, random_world

ENTITIES = default_entities()
CRIME = Crime(room="r1", time="t2", item="i1")
ALL = set(ENTITIES.suspects)


# Base rules R1-R3 ------------------------------------------------------------------------


def test_no_clues_leaves_every_suspect_possible() -> None:
    assert possible_culprits(ENTITIES, CRIME, []) == ALL
    assert entails_culprit(ENTITIES, CRIME, []) is None


def test_r1_item_is_unique_so_a_direct_carry_clue_names_the_culprit() -> None:
    clues: list[Clue] = [Carries(s="s3", i="i1")]
    assert possible_culprits(ENTITIES, CRIME, clues) == {"s3"}
    assert entails_culprit(ENTITIES, CRIME, clues) == "s3"


def test_r1_each_suspect_carries_one_item() -> None:
    # s1 holds i2, so s1 cannot also hold the crime item i1.
    assert "s1" not in possible_culprits(ENTITIES, CRIME, [Carries(s="s1", i="i2")])


def test_not_carries_removes_only_that_suspect() -> None:
    clues: list[Clue] = [NotCarries(s="s1", i="i1"), NotCarries(s="s2", i="i1")]
    assert possible_culprits(ENTITIES, CRIME, clues) == ALL - {"s1", "s2"}


def test_r3_culprit_must_be_in_crime_room_at_crime_time() -> None:
    # s2 is in r4 at the crime time (t2), so s2 cannot be the carrier of i1.
    assert "s2" not in possible_culprits(ENTITIES, CRIME, [At(s="s2", r="r4", t="t2")])


def test_r3_does_not_constrain_other_times() -> None:
    assert "s2" in possible_culprits(ENTITIES, CRIME, [At(s="s2", r="r4", t="t1")])


def test_r3_combines_with_count_to_pin_the_culprit() -> None:
    # Exactly one person in the crime room at the crime time, and that is s5.
    clues: list[Clue] = [Count(r="r1", t="t2", n=1), At(s="s5", r="r1", t="t2")]
    assert possible_culprits(ENTITIES, CRIME, clues) == {"s5"}


def test_contradictory_clues_leave_no_possible_culprit() -> None:
    clues: list[Clue] = [Carries(s="s1", i="i1"), Carries(s="s2", i="i1")]
    assert possible_culprits(ENTITIES, CRIME, clues) == set()
    assert entails_culprit(ENTITIES, CRIME, clues) is None


# Sanity: the true world is always consistent with true clues -----------------------------


@pytest.mark.parametrize("seed", range(20))
def test_true_world_is_consistent_with_all_true_clues(seed: int) -> None:
    sc = generate_world(seed)
    clues = enumerate_true_clues(sc.entities, sc.world)
    assert satisfiable_with_world(sc.entities, sc.crime, clues, sc.world)
    assert sc.culprit in possible_culprits(sc.entities, sc.crime, clues[:20])


def test_a_false_clue_makes_the_true_world_inconsistent() -> None:
    sc = generate_world(1)
    wrong_room = next(r for r in sc.entities.rooms if r != sc.world.room_of("s1", "t1"))
    false_clue = At(s="s1", r=wrong_room, t="t1")
    assert not satisfiable_with_world(sc.entities, sc.crime, [false_clue], sc.world)


# Encoding vs. evaluate(): to_constraints must agree with the plain-Python meaning --------


def test_to_constraints_agrees_with_evaluate_for_every_clue_type() -> None:
    rng = random.Random(2024)
    outcomes: Counter[tuple[str, bool]] = Counter()
    for _ in range(40):
        world = random_world(rng, ENTITIES)
        candidates = [random_clue(rng, ENTITIES, t) for t in CLUE_TYPES for _ in range(2)]
        true_pool = enumerate_true_clues(ENTITIES, world)
        candidates += rng.sample(true_pool, 8)  # guarantee plenty of true instances
        for clue in candidates:
            expected = clue.evaluate(world)
            actual = satisfiable_with_world(ENTITIES, None, [clue], world)
            assert actual == expected, f"{clue!r}: evaluate={expected}, solver={actual}"
            outcomes[(clue.type, expected)] += 1
    for clue_type in CLUE_TYPES:
        assert outcomes[(clue_type, True)] > 0, f"no true {clue_type} case exercised"
        assert outcomes[(clue_type, False)] > 0, f"no false {clue_type} case exercised"


def test_suspect_possible_agrees_with_possible_culprits() -> None:
    from dailycase.solver import suspect_possible

    for seed in range(8):
        sc = generate_world(seed)
        clues = random.Random(seed).sample(enumerate_true_clues(sc.entities, sc.world), 6)
        possible = possible_culprits(sc.entities, sc.crime, clues)
        for s in sc.entities.suspects:
            assert suspect_possible(sc.entities, sc.crime, clues, s) == (s in possible), (
                f"seed {seed}, suspect {s}"
            )
