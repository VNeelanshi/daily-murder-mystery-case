"""Builders shared by the M3 tests. Everything here is offline and deterministic."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date

from pydantic import TypeAdapter

from dailycase.clues import Clue
from dailycase.generate import build_case
from dailycase.schema import CaseFile, Solution
from dailycase.settings import load_settings
from dailycase.story import STORY_SYSTEM, StoryFacts, StoryOutput, Testimony, story_facts
from dailycase.verify import EXTRACT_SYSTEM

SETTINGS = load_settings()
DAY = date(2026, 12, 9)
CLUE_ADAPTER: TypeAdapter[Clue] = TypeAdapter(Clue)


def template_case(seed: int = 1) -> tuple[CaseFile, Solution]:
    return build_case(seed, DAY, SETTINGS)


def clue_map(case: CaseFile) -> dict[str, Clue]:
    return {c.id: CLUE_ADAPTER.validate_python({"type": c.type, **c.args}) for c in case.clues}


def facts_for(case: CaseFile, solution: Solution) -> StoryFacts:
    return story_facts(case, solution.culprit, clue_map(case))


def culprit_of(case: CaseFile, solution: Solution):
    return next(s for s in case.entities.suspects if s.id == solution.culprit)


def good_output(case: CaseFile, solution: Solution) -> StoryOutput:
    culprit = culprit_of(case, solution).name
    return StoryOutput(
        title="A Quiet Evening Interrupted",
        intro="The evening began calmly, but by the end of it everyone had a story to tell.",
        testimonies=[
            Testimony(clue_id=c.id, speaker=c.speaker, text=f"Mind you: {c.text}")
            for c in case.clues
        ],
        reveal_template=solution.reveal.replace(culprit, "{culprit}"),
    )


def extraction_json(per_clue: dict[str, list[dict]]) -> str:
    return json.dumps(
        {"extractions": [{"clue_id": cid, "clues": clues} for cid, clues in per_clue.items()]}
    )


def faithful_extraction(case: CaseFile) -> dict[str, list[dict]]:
    return {c.id: [{"type": c.type, **c.args}] for c in case.clues}


def perfect_handler(retell: Callable[[str], str] = lambda text: f"Word is that {text}"):
    """A FakeLLM handler that writes a faithful story and extracts exactly what it wrote."""
    clues_by_id: dict[str, dict] = {}

    def handler(system: str, user: str) -> str:
        payload = json.loads(user)
        if system == STORY_SYSTEM:
            facts = payload["facts"]
            clues_by_id.clear()
            clues_by_id.update({c["id"]: c for c in facts["clues"]})
            return json.dumps(
                {
                    "title": f"Trouble at {facts['place']}",
                    "intro": f"Something went wrong at {facts['place']} tonight.",
                    "testimonies": [
                        {"clue_id": c["id"], "speaker": c["speaker"], "text": retell(c["meaning"])}
                        for c in facts["clues"]
                    ],
                    "reveal_template": "{culprit} was holding it all along.",
                }
            )
        assert system == EXTRACT_SYSTEM, "unexpected system prompt"
        return extraction_json(
            {
                t["clue_id"]: [{"type": clues_by_id[t["clue_id"]]["type"],
                                **clues_by_id[t["clue_id"]]["args"]}]
                for t in payload["testimonies"]
            }
        )

    return handler
