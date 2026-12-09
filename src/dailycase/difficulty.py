from __future__ import annotations

from collections.abc import Sequence

from .clues import Clue
from .schema import DifficultyOut

# Provisional thresholds, not calibrated against human solve times (SPEC section 6a fallback).
EASY_MAX_SCORE = 14
MEDIUM_MAX_SCORE = 20


def provisional_score(core: Sequence[Clue]) -> int:
    """core_size + 2 * distinct_clue_types."""
    return len(core) + 2 * len({c.type for c in core})


def tier_for_score(score: int) -> str:
    if score <= EASY_MAX_SCORE:
        return "easy"
    if score <= MEDIUM_MAX_SCORE:
        return "medium"
    return "hard"


def difficulty_for(core: Sequence[Clue]) -> DifficultyOut:
    score = provisional_score(core)
    return DifficultyOut(tier=tier_for_score(score), score=score, method="provisional")
