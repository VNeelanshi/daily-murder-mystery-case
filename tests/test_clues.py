from __future__ import annotations

import random

import pytest
from pydantic import TypeAdapter

from dailycase.clues import (
    Apart,
    At,
    Carries,
    Clue,
    Count,
    NotAt,
    NotCarries,
    Together,
    WithCarrier,
    enumerate_true_clues,
)
from dailycase.schema import World, default_entities
from dailycase.world import generate_world
from helpers import CLUE_TYPES, random_clue, random_world

ENTITIES = default_entities()
CLUE_ADAPTER: TypeAdapter[Clue] = TypeAdapter(Clue)

# Hand-built world so evaluate() is checked against facts a human can read.
#   t1: s1,s2 in r1 | s3 in r2 | s4,s5,s6 in r3
#   t2: s1 in r1 | s2 in r2 | s3 in r2 | s4,s5,s6 in r3
#   t3: everyone in r4
HAND = World(
    location={
        "s1": {"t1": "r1", "t2": "r1", "t3": "r4"},
        "s2": {"t1": "r1", "t2": "r2", "t3": "r4"},
        "s3": {"t1": "r2", "t2": "r2", "t3": "r4"},
        "s4": {"t1": "r3", "t2": "r3", "t3": "r4"},
        "s5": {"t1": "r3", "t2": "r3", "t3": "r4"},
        "s6": {"t1": "r3", "t2": "r3", "t3": "r4"},
    },
    carries={"s1": "i1", "s2": "i2", "s3": "i3", "s4": "i4", "s5": "i5", "s6": "i6"},
)


# AC4 -------------------------------------------------------------------------------------


@pytest.mark.parametrize("seed", range(30))
def test_every_enumerated_clue_is_true_in_the_world(seed: int) -> None:
    sc = generate_world(seed)
    for clue in enumerate_true_clues(sc.entities, sc.world):
        assert clue.evaluate(sc.world), f"seed {seed}: {clue!r} is false in its own world"


def test_enumeration_covers_every_clue_type() -> None:
    seen = {c.type for seed in range(5) for c in enumerate_true_clues(*_ew(seed))}
    assert seen == set(CLUE_TYPES)


def test_enumeration_is_stable_sorted_and_duplicate_free() -> None:
    e, w = _ew(4)
    first, second = enumerate_true_clues(e, w), enumerate_true_clues(e, w)
    assert first == second
    keys = [c.normalize() for c in first]
    assert len(set(keys)) == len(keys)
    assert keys == sorted(keys, key=lambda k: tuple(str(x) for x in k))


def test_enumeration_is_complete_for_hand_world() -> None:
    clues = enumerate_true_clues(ENTITIES, HAND)
    keys = {c.normalize() for c in clues}
    assert At(s="s1", r="r1", t="t1").normalize() in keys
    assert At(s="s1", r="r2", t="t1").normalize() not in keys
    assert Count(r="r3", t="t1", n=3).normalize() in keys
    assert Count(r="r3", t="t1", n=2).normalize() not in keys
    assert Count(r="r5", t="t1", n=0).normalize() in keys  # empty rooms are countable
    assert Together(s1="s1", s2="s2", t="t1").normalize() in keys
    assert Apart(s1="s1", s2="s2", t="t2").normalize() in keys
    assert WithCarrier(s="s3", i="i2", t="t2").normalize() in keys


def _ew(seed: int):
    sc = generate_world(seed)
    return sc.entities, sc.world


# evaluate(): each type, one true and one false case --------------------------------------


@pytest.mark.parametrize(
    ("clue", "expected"),
    [
        (At(s="s1", r="r1", t="t1"), True),
        (At(s="s1", r="r2", t="t1"), False),
        (NotAt(s="s1", r="r2", t="t1"), True),
        (NotAt(s="s1", r="r1", t="t1"), False),
        (Together(s1="s1", s2="s2", t="t1"), True),
        (Together(s1="s1", s2="s2", t="t2"), False),
        (Apart(s1="s1", s2="s2", t="t2"), True),
        (Apart(s1="s1", s2="s2", t="t1"), False),
        (Carries(s="s2", i="i2"), True),
        (Carries(s="s2", i="i1"), False),
        (NotCarries(s="s2", i="i1"), True),
        (NotCarries(s="s2", i="i2"), False),
        (WithCarrier(s="s3", i="i2", t="t2"), True),  # s2 carries i2, both in r2 at t2
        (WithCarrier(s="s3", i="i2", t="t1"), False),
        (WithCarrier(s="s1", i="i1", t="t1"), True),  # carrier is the speaker themself
        (Count(r="r3", t="t1", n=3), True),
        (Count(r="r3", t="t1", n=2), False),
        (Count(r="r6", t="t1", n=0), True),
    ],
)
def test_evaluate_on_hand_world(clue: Clue, expected: bool) -> None:
    assert clue.evaluate(HAND) is expected


# normalize() -----------------------------------------------------------------------------


def test_normalize_ignores_pair_order_for_symmetric_clues() -> None:
    assert (
        Together(s1="s1", s2="s2", t="t1").normalize()
        == Together(s1="s2", s2="s1", t="t1").normalize()
    )
    assert (
        Apart(s1="s3", s2="s4", t="t2").normalize() == Apart(s1="s4", s2="s3", t="t2").normalize()
    )


def test_normalize_distinguishes_different_clues() -> None:
    assert At(s="s1", r="r1", t="t1").normalize() != NotAt(s="s1", r="r1", t="t1").normalize()
    assert Carries(s="s1", i="i1").normalize() != Carries(s="s1", i="i2").normalize()
    assert Count(r="r1", t="t1", n=1).normalize() != Count(r="r1", t="t1", n=2).normalize()
    assert Together(s1="s1", s2="s2", t="t1").normalize() != Apart(
        s1="s1", s2="s2", t="t1"
    ).normalize()


def test_clues_round_trip_through_json_with_same_normal_form() -> None:
    rng = random.Random(0)
    for clue_type in CLUE_TYPES:
        clue = random_clue(rng, ENTITIES, clue_type)
        again = CLUE_ADAPTER.validate_json(CLUE_ADAPTER.dump_json(clue))
        assert type(again) is type(clue)
        assert again.normalize() == clue.normalize()


# render() --------------------------------------------------------------------------------

LABELS = {
    "s1": "Plum",
    "s2": "Green",
    "r2": "Study",
    "t3": "10 PM",
    "i1": "rope",
}


def test_render_uses_labels() -> None:
    text = At(s="s1", r="r2", t="t3").render(LABELS)
    assert "Plum" in text and "Study" in text and "10 PM" in text
    assert "Green" in Together(s1="s1", s2="s2", t="t3").render(LABELS)
    assert "rope" in Carries(s="s1", i="i1").render(LABELS)


def test_render_falls_back_to_ids_for_missing_labels() -> None:
    assert "r5" in At(s="s1", r="r5", t="t3").render(LABELS)


def test_render_distinguishes_negations() -> None:
    assert At(s="s1", r="r2", t="t3").render(LABELS) != NotAt(s="s1", r="r2", t="t3").render(
        LABELS
    )
    assert Carries(s="s1", i="i1").render(LABELS) != NotCarries(s="s1", i="i1").render(LABELS)
    assert Together(s1="s1", s2="s2", t="t3").render(LABELS) != Apart(
        s1="s1", s2="s2", t="t3"
    ).render(LABELS)


def test_render_count_states_the_number() -> None:
    assert "3" in Count(r="r2", t="t3", n=3).render(LABELS) or "three" in Count(
        r="r2", t="t3", n=3
    ).render(LABELS)


def test_random_world_helper_is_a_valid_r1_r2_world() -> None:
    w = random_world(random.Random(1), ENTITIES)
    assert sorted(w.carries.values()) == sorted(ENTITIES.items)
