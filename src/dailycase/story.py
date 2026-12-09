from __future__ import annotations

import random
from collections.abc import Mapping
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .clues import Clue
from .llm import LLMClient
from .schema import CaseFile, StoryOut
from .settings import Setting

MAX_TESTIMONY_WORDS = 40  # SPEC says "about 35"; this is the hard cap the checker enforces
MAX_STORY_ATTEMPTS = 3

STORY_SYSTEM = "story-writer system prompt (filled in during implementation)"


def template_story(
    setting: Setting,
    rng: random.Random,
    *,
    place: str,
    victim: str,
    npc: str,
    room: str,
    time: str,
    item: str,
) -> StoryOut:
    """Deterministic, offline story. Never names a suspect, so it cannot hint at the culprit."""
    intro = rng.choice(setting.intro_templates).format(
        victim=victim, room=room, time=time, item=item.lower(), npc=npc, place=place
    )
    return StoryOut(title=f"The {item} at {place}", intro=intro)


def template_reveal(setting: Setting, *, culprit: str, item: str, room: str, time: str) -> str:
    return setting.reveal_template.format(
        culprit=culprit, item=item.lower(), room=room, time=time
    )


# --- LLM story layer -------------------------------------------------------------------------


class NamedId(BaseModel):
    id: str
    name: str


class ClueFact(BaseModel):
    """One verified clue, as handed to the writer. `meaning` is the template rendering."""

    id: str
    speaker: str
    speaker_name: str
    type: str
    args: dict[str, str | int]
    meaning: str


class StoryFacts(BaseModel):
    """Everything the writer may see. The culprit's name is kept out of every dump."""

    model_config = ConfigDict(frozen=True)

    theme: str
    place: str
    victim: str
    npc_name: str
    crime_room: str
    crime_time: str
    crime_item: str
    suspects: list[NamedId]
    rooms: list[NamedId]
    times: list[NamedId]
    items: list[NamedId]
    clues: list[ClueFact]
    culprit_name: str = Field(exclude=True)


class Testimony(BaseModel):
    clue_id: str
    speaker: str
    text: str


class StoryOutput(BaseModel):
    title: str
    intro: str
    testimonies: list[Testimony]
    reveal_template: str


class StoryResult(BaseModel):
    story: StoryOutput | None
    source: Literal["llm", "template"]
    attempts: int
    model: str | None
    problems: list[str] = []


def story_facts(case: CaseFile, culprit_id: str, clues: Mapping[str, Clue]) -> StoryFacts:
    raise NotImplementedError


def build_story_prompt(facts: StoryFacts, feedback: list[str]) -> tuple[str, str]:
    """(system, user). The user message is JSON: {"facts": ..., "feedback": [...]}."""
    raise NotImplementedError


def parse_story(text: str) -> StoryOutput:
    """Parse the model reply (tolerating a markdown code fence). Raises ValueError."""
    raise NotImplementedError


def check_story(facts: StoryFacts, output: StoryOutput) -> list[str]:
    """Structural problems, empty if the story is acceptable. Pure and offline."""
    raise NotImplementedError


def write_story(
    facts: StoryFacts, clues: Mapping[str, Clue], llm: LLMClient
) -> StoryResult:
    """Write, check, round-trip verify; retry up to MAX_STORY_ATTEMPTS, else report failure."""
    raise NotImplementedError
