from __future__ import annotations

import pytest

from dailycase.generate import compute_eliminations, generate_formal
from dailycase.solver import suspect_possible


@pytest.mark.parametrize("seed", range(10))
def test_eliminations_rule_out_each_non_culprit_minimally(seed: int) -> None:
    f = generate_formal(seed)
    e, crime = f.scenario.entities, f.scenario.crime
    result = compute_eliminations(f)

    assert set(result) == set(e.suspects) - {f.scenario.culprit}

    core_keys = {c.normalize() for c in f.core}
    for suspect, subset in result.items():
        assert subset, f"seed {seed}: no clues eliminate {suspect}"
        assert {c.normalize() for c in subset} <= core_keys, f"seed {seed}: non-core clue used"
        assert not suspect_possible(e, crime, subset, suspect), (
            f"seed {seed}: {suspect} still possible under their elimination set"
        )
        for i in range(len(subset)):
            smaller = subset[:i] + subset[i + 1 :]
            assert suspect_possible(e, crime, smaller, suspect), (
                f"seed {seed}: elimination set for {suspect} is not minimal"
            )
