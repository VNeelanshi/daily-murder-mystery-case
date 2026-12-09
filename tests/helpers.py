"""Test-only builders. The real generator (clue-set selection, minimization) arrives in M2;
these exist so AC2/AC3 can be exercised against the M1 engine in the meantime."""

from __future__ import annotations

import random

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
from dailycase.schema import Entities, Scenario, World
from dailycase.solver import possible_culprits

CLUE_TYPES = (
    "AT",
    "NOT_AT",
    "TOGETHER",
    "APART",
    "CARRIES",
    "NOT_CARRIES",
    "WITH_CARRIER",
    "COUNT",
)


def random_world(rng: random.Random, entities: Entities) -> World:
    """Satisfies R1 and R2 only (no crime), so it can be true or false against any clue."""
    items = list(entities.items)
    rng.shuffle(items)
    return World(
        location={s: {t: rng.choice(entities.rooms) for t in entities.times}
                  for s in entities.suspects},
        carries=dict(zip(entities.suspects, items, strict=True)),
    )


def random_clue(rng: random.Random, entities: Entities, clue_type: str) -> Clue:
    s, r, t, i = (
        rng.choice(entities.suspects),
        rng.choice(entities.rooms),
        rng.choice(entities.times),
        rng.choice(entities.items),
    )
    s1, s2 = rng.sample(entities.suspects, 2)
    match clue_type:
        case "AT":
            return At(s=s, r=r, t=t)
        case "NOT_AT":
            return NotAt(s=s, r=r, t=t)
        case "TOGETHER":
            return Together(s1=s1, s2=s2, t=t)
        case "APART":
            return Apart(s1=s1, s2=s2, t=t)
        case "CARRIES":
            return Carries(s=s, i=i)
        case "NOT_CARRIES":
            return NotCarries(s=s, i=i)
        case "WITH_CARRIER":
            return WithCarrier(s=s, i=i, t=t)
        case "COUNT":
            return Count(r=r, t=t, n=rng.randint(0, 3))
    raise ValueError(f"unknown clue type {clue_type!r}")


def build_sufficient_clue_set(scenario: Scenario, rng: random.Random) -> list[Clue]:
    """Shortest shuffled prefix of true clues that entails the culprit, then greedy deletion."""
    true_clues = enumerate_true_clues(scenario.entities, scenario.world)
    rng.shuffle(true_clues)
    only_culprit = {scenario.culprit}

    def entails(clues: list[Clue]) -> bool:
        return possible_culprits(scenario.entities, scenario.crime, clues) == only_culprit

    assert entails(true_clues), f"seed {scenario.seed}: all true clues fail to entail the culprit"
    lo, hi = 0, len(true_clues)
    while lo < hi:  # entailment is monotone in the clue set, so binary search the prefix length
        mid = (lo + hi) // 2
        if entails(true_clues[:mid]):
            hi = mid
        else:
            lo = mid + 1
    core = true_clues[:lo]
    for clue in rng.sample(core, len(core)):
        trial = [c for c in core if c is not clue]
        if entails(trial):
            core = trial
    return core
