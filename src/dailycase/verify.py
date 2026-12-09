from __future__ import annotations

from collections.abc import Mapping, Sequence

from .clues import Clue
from .llm import LLMClient
from .story import StoryFacts, Testimony

EXTRACT_SYSTEM = "clue-extractor system prompt (filled in during implementation)"


def build_extraction_prompt(
    facts: StoryFacts, testimonies: Sequence[Testimony]
) -> tuple[str, str]:
    """(system, user). The user message is JSON with only the entity lists and the testimony
    texts: never the original clues, roles, speakers' intent, or the culprit."""
    raise NotImplementedError


def parse_extraction(text: str) -> dict[str, list[Clue]]:
    """clue_id -> clues the extractor found in that testimony. Raises ValueError if malformed."""
    raise NotImplementedError


def find_drift(
    original: Mapping[str, Clue], extracted: Mapping[str, list[Clue]]
) -> list[str]:
    """Clue ids whose extraction is not exactly the original clue (compared by normalize())."""
    raise NotImplementedError


def round_trip(
    facts: StoryFacts,
    original: Mapping[str, Clue],
    testimonies: Sequence[Testimony],
    llm: LLMClient,
) -> list[str]:
    """Drifted clue ids; every id counts as drifted if the extractor reply is unusable."""
    raise NotImplementedError
