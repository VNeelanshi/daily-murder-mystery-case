from __future__ import annotations

import os
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

from dailycase import generate
from dailycase.generate import (
    LAUNCH_DATE,
    MAX_CORE_CLUES,
    MAX_SUBSEEDS,
    GenerationError,
    case_number,
    generate_formal,
    seed_for_date,
)
from dailycase.solver import possible_culprits
from z3_check import z3_possible_culprits

SRC = Path(__file__).resolve().parent.parent / "src"
QUICK_SEEDS = range(10)


def _check_formal(seed: int, with_z3: bool) -> None:
    f = generate_formal(seed)
    sc = f.scenario
    culprit = {sc.culprit}

    # AC2: the core alone entails exactly the true culprit.
    assert possible_culprits(sc.entities, sc.crime, f.core) == culprit, f"seed {seed}: CP-SAT"
    if with_z3:
        assert z3_possible_culprits(sc.entities, sc.crime, f.core) == culprit, f"seed {seed}: Z3"

    # AC3: removing any single core clue frees at least one more suspect.
    for i, dropped in enumerate(f.core):
        rest = f.core[:i] + f.core[i + 1 :]
        got = possible_culprits(sc.entities, sc.crime, rest)
        assert len(got) >= 2, f"seed {seed}: core clue {dropped!r} is redundant"


@pytest.mark.parametrize("seed", QUICK_SEEDS)
def test_core_entails_one_culprit_and_is_minimal(seed: int) -> None:
    _check_formal(seed, with_z3=True)


@pytest.mark.slow
def test_generator_entailment_and_minimality_over_1000_seeds() -> None:
    failures = []
    for seed in range(1000):
        try:
            _check_formal(seed, with_z3=True)
        except GenerationError as exc:
            failures.append(str(exc))
    assert len(failures) <= 20, f"yield below 98%: {len(failures)} failures, e.g. {failures[:3]}"


# AC1 -------------------------------------------------------------------------------------


@pytest.mark.parametrize("seed", [0, 1, 7, 2024])
def test_same_seed_gives_identical_formal_case(seed: int) -> None:
    assert generate_formal(seed).model_dump_json() == generate_formal(seed).model_dump_json()


def test_formal_case_is_independent_of_python_hash_randomization() -> None:
    code = (
        "from dailycase.generate import generate_formal; "
        "print(generate_formal(7).model_dump_json())"
    )
    outputs = set()
    for hash_seed in ("1", "2"):
        env = {**os.environ, "PYTHONHASHSEED": hash_seed, "PYTHONPATH": str(SRC)}
        run = subprocess.run(
            [sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True
        )
        outputs.add(run.stdout.strip())
    assert len(outputs) == 1


# AC4 and structure ------------------------------------------------------------------------


@pytest.mark.parametrize("seed", QUICK_SEEDS)
def test_every_core_and_herring_clue_is_true(seed: int) -> None:
    f = generate_formal(seed)
    for clue in [*f.core, *f.herrings]:
        assert clue.evaluate(f.scenario.world), f"seed {seed}: false clue {clue!r}"


@pytest.mark.parametrize("seed", QUICK_SEEDS)
def test_core_size_and_herring_count_within_spec(seed: int) -> None:
    f = generate_formal(seed)
    assert 1 <= len(f.core) <= MAX_CORE_CLUES
    assert 1 <= len(f.herrings) <= 3
    keys = [c.normalize() for c in [*f.core, *f.herrings]]
    assert len(set(keys)) == len(keys), f"seed {seed}: a clue appears twice"


@pytest.mark.parametrize("seed", QUICK_SEEDS)
def test_attempt_is_within_the_subseed_budget(seed: int) -> None:
    assert 0 <= generate_formal(seed).attempt < MAX_SUBSEEDS


def test_generation_error_names_the_seed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(generate, "MAX_CORE_CLUES", 0)
    with pytest.raises(GenerationError, match="seed 5"):
        generate_formal(5)


# Dates -----------------------------------------------------------------------------------


def test_seed_for_date_is_stable_and_distinct() -> None:
    days = [LAUNCH_DATE + timedelta(days=i) for i in range(60)]
    seeds = [seed_for_date(d) for d in days]
    assert seeds == [seed_for_date(d) for d in days]
    assert len(set(seeds)) == len(seeds)
    assert all(isinstance(s, int) and s >= 0 for s in seeds)


def test_seed_for_date_does_not_depend_on_hash_randomization() -> None:
    code = (
        "from datetime import date; from dailycase.generate import seed_for_date; "
        "print(seed_for_date(date(2026, 12, 9)))"
    )
    outputs = set()
    for hash_seed in ("1", "2"):
        env = {**os.environ, "PYTHONHASHSEED": hash_seed, "PYTHONPATH": str(SRC)}
        run = subprocess.run(
            [sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True
        )
        outputs.add(run.stdout.strip())
    assert len(outputs) == 1


def test_case_numbers_count_from_the_launch_date() -> None:
    assert case_number(date(2026, 12, 8)) == 1
    assert case_number(date(2026, 12, 9)) == 2
    assert case_number(date(2027, 1, 7)) == 31
