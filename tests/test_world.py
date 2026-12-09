from __future__ import annotations

import json
import os
import random
import subprocess
import sys
from pathlib import Path

import pytest

from dailycase.schema import N_ITEMS, N_ROOMS, N_SUSPECTS, N_TIMES, Scenario, default_entities
from dailycase.world import check_world, generate_world

SRC = Path(__file__).resolve().parent.parent / "src"
SEEDS = range(200)


def test_default_entities_have_the_spec_dimensions() -> None:
    e = default_entities()
    assert (len(e.suspects), len(e.rooms), len(e.times), len(e.items)) == (
        N_SUSPECTS,
        N_ROOMS,
        N_TIMES,
        N_ITEMS,
    )


# AC1 -------------------------------------------------------------------------------------


@pytest.mark.parametrize("seed", [0, 1, 7, 12345, 2**31])
def test_same_seed_gives_identical_scenario(seed: int) -> None:
    assert generate_world(seed).model_dump_json() == generate_world(seed).model_dump_json()


def test_different_seeds_give_different_worlds() -> None:
    dumps = {generate_world(seed).model_dump_json() for seed in range(20)}
    assert len(dumps) > 1


def test_generation_is_independent_of_python_hash_randomization() -> None:
    code = "from dailycase.world import generate_world; print(generate_world(42).model_dump_json())"
    outputs = []
    for hash_seed in ("1", "2", "3"):
        env = {**os.environ, "PYTHONHASHSEED": hash_seed, "PYTHONPATH": str(SRC)}
        result = subprocess.run(
            [sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True
        )
        outputs.append(result.stdout.strip())
    assert len(set(outputs)) == 1, "world differs across PYTHONHASHSEED values"


def test_generation_does_not_touch_global_random_state() -> None:
    random.seed(99)
    before = random.getstate()
    generate_world(5)
    assert random.getstate() == before


# Truth-generation constraints (SPEC section 2) -------------------------------------------


@pytest.mark.parametrize("seed", SEEDS)
def test_generated_world_satisfies_rules(seed: int) -> None:
    assert check_world(generate_world(seed)) == [], f"seed {seed}"


def test_crime_room_holds_two_to_four_and_includes_culprit() -> None:
    for seed in SEEDS:
        sc = generate_world(seed)
        occupants = sc.world.occupants(sc.crime.room, sc.crime.time)
        assert 2 <= len(occupants) <= 4, f"seed {seed}: {len(occupants)} in crime room"
        assert sc.culprit in occupants, f"seed {seed}: culprit not in crime room"


def test_every_suspect_has_a_room_at_every_time_and_items_are_a_bijection() -> None:
    for seed in range(50):
        sc = generate_world(seed)
        e = sc.entities
        assert set(sc.world.location) == set(e.suspects)
        for by_time in sc.world.location.values():
            assert set(by_time) == set(e.times)
            assert set(by_time.values()) <= set(e.rooms)
        assert sorted(sc.world.carries.values()) == sorted(e.items)


# check_world must actually catch violations ------------------------------------------------


def _valid() -> Scenario:
    return generate_world(3)


def test_check_world_flags_duplicate_item() -> None:
    sc = _valid()
    carries = dict(sc.world.carries)
    first, second = list(carries)[:2]
    carries[second] = carries[first]
    bad = sc.model_copy(update={"world": sc.world.model_copy(update={"carries": carries})})
    assert check_world(bad), "duplicate item (R1) not flagged"


def test_check_world_flags_culprit_outside_crime_room() -> None:
    sc = _valid()
    other_room = next(r for r in sc.entities.rooms if r != sc.crime.room)
    location = {s: dict(by_time) for s, by_time in sc.world.location.items()}
    location[sc.culprit][sc.crime.time] = other_room
    bad = sc.model_copy(update={"world": sc.world.model_copy(update={"location": location})})
    assert check_world(bad), "culprit outside crime room (R3) not flagged"


def test_check_world_flags_crowded_crime_room() -> None:
    sc = _valid()
    location = {s: dict(by_time) for s, by_time in sc.world.location.items()}
    for s in sc.entities.suspects:
        location[s][sc.crime.time] = sc.crime.room
    bad = sc.model_copy(update={"world": sc.world.model_copy(update={"location": location})})
    assert check_world(bad), "6 suspects in the crime room not flagged"


def test_check_world_flags_missing_location() -> None:
    sc = _valid()
    location = {s: dict(by_time) for s, by_time in sc.world.location.items()}
    del location[sc.entities.suspects[0]][sc.entities.times[0]]
    bad = sc.model_copy(update={"world": sc.world.model_copy(update={"location": location})})
    assert check_world(bad), "missing location (R2) not flagged"


def test_check_world_output_is_json_serializable() -> None:
    json.dumps(check_world(_valid()))
