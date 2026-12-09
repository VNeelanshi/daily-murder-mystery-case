"""AC2 (entailment, CP-SAT cross-checked by Z3) and AC3 (minimality).

Core clue sets come from tests/helpers.py until the real generator lands in M2; M2 re-runs
these checks against generator output."""

from __future__ import annotations

import random

import pytest

from dailycase.clues import enumerate_true_clues
from dailycase.solver import possible_culprits
from dailycase.world import generate_world
from helpers import build_sufficient_clue_set
from z3_check import z3_possible_culprits

QUICK_SEEDS = range(10)
FULL_SEEDS = range(1000)


def check_seed(seed: int) -> None:
    sc = generate_world(seed)
    core = build_sufficient_clue_set(sc, random.Random(seed))

    # AC2: exactly one culprit, in both solvers, and it is the true one.
    assert possible_culprits(sc.entities, sc.crime, core) == {sc.culprit}, f"seed {seed}: CP-SAT"
    assert z3_possible_culprits(sc.entities, sc.crime, core) == {sc.culprit}, f"seed {seed}: Z3"

    # AC4 on the core while we are here.
    assert all(c.evaluate(sc.world) for c in core), f"seed {seed}: false clue in core"

    # AC3: dropping any single clue frees at least one more suspect, and the solvers agree.
    for i, dropped in enumerate(core):
        rest = core[:i] + core[i + 1 :]
        cp = possible_culprits(sc.entities, sc.crime, rest)
        z3_ = z3_possible_culprits(sc.entities, sc.crime, rest)
        assert len(cp) >= 2, f"seed {seed}: core not minimal, {dropped!r} is redundant"
        assert cp == z3_, (
            f"seed {seed}: CP-SAT {sorted(cp)} != Z3 {sorted(z3_)} without {dropped!r}"
        )


@pytest.mark.parametrize("seed", QUICK_SEEDS)
def test_core_entails_exactly_one_culprit_and_is_minimal(seed: int) -> None:
    check_seed(seed)


@pytest.mark.slow
def test_entailment_and_minimality_over_1000_seeds() -> None:
    for seed in FULL_SEEDS:
        check_seed(seed)


@pytest.mark.parametrize("seed", range(10))
def test_cp_sat_and_z3_agree_on_arbitrary_partial_clue_sets(seed: int) -> None:
    """Includes under-constrained sets, where the answer is several suspects, not one."""
    sc = generate_world(seed)
    rng = random.Random(seed)
    true_clues = enumerate_true_clues(sc.entities, sc.world)
    for size in (0, 1, 3, 6, 10, 15):
        subset = rng.sample(true_clues, size)
        cp = possible_culprits(sc.entities, sc.crime, subset)
        z3_ = z3_possible_culprits(sc.entities, sc.crime, subset)
        assert cp == z3_, f"seed {seed}, size {size}: CP-SAT {sorted(cp)} != Z3 {sorted(z3_)}"
        assert sc.culprit in cp, f"seed {seed}: true culprit excluded by true clues"
