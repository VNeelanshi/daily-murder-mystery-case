from __future__ import annotations

from dailycase.clues import At, Carries, Clue, Count, NotCarries
from dailycase.difficulty import (
    EASY_MAX_SCORE,
    MEDIUM_MAX_SCORE,
    difficulty_for,
    provisional_score,
    tier_for_score,
)

CORE: list[Clue] = [
    At(s="s1", r="r1", t="t1"),
    At(s="s2", r="r1", t="t1"),
    Carries(s="s3", i="i1"),
    NotCarries(s="s4", i="i2"),
    Count(r="r1", t="t1", n=2),
]  # 5 clues, 4 distinct types


def test_score_is_core_size_plus_twice_distinct_types() -> None:
    assert provisional_score(CORE) == 5 + 2 * 4


def test_score_ignores_clue_order() -> None:
    assert provisional_score(list(reversed(CORE))) == provisional_score(CORE)


def test_tier_boundaries() -> None:
    assert tier_for_score(EASY_MAX_SCORE) == "easy"
    assert tier_for_score(EASY_MAX_SCORE + 1) == "medium"
    assert tier_for_score(MEDIUM_MAX_SCORE) == "medium"
    assert tier_for_score(MEDIUM_MAX_SCORE + 1) == "hard"
    assert tier_for_score(0) == "easy"


def test_difficulty_for_labels_the_method_as_provisional() -> None:
    d = difficulty_for(CORE)
    assert (d.score, d.method, d.tier) == (13, "provisional", "easy")
