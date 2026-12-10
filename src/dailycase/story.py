from __future__ import annotations

import json
import random
import re
from collections import Counter
from collections.abc import Mapping
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .clues import Clue
from .llm import LLMClient, LLMError, extract_json
from .schema import CaseFile, StoryOut
from .settings import Setting

MAX_TESTIMONY_WORDS = 40  # SPEC says "about 35"; this is the hard cap the checker enforces
MAX_STORY_ATTEMPTS = 3
CULPRIT_PLACEHOLDER = "{culprit}"

STORY_SYSTEM = f"""You write the prose for a cozy murder-mystery puzzle. Every fact is already \
fixed and verified by code. You only phrase those facts; you never invent or change any.

Reply with ONE JSON object and nothing else:
{{"title": str, "intro": str,
  "testimonies": [{{"clue_id": str, "speaker": str, "text": str}}],
  "reveal_template": str}}

Rules:
- Write exactly one testimony per clue in "facts.clues", in the same order, copying clue_id and \
speaker unchanged.
- Each testimony states exactly the one fact given in that clue's "meaning" and no other fact \
about rooms, items, times or anyone's whereabouts. Do not add, infer or soften anything.
- Use the suspect names, room names, times and item names exactly as given in the facts.
- At most 35 words per testimony. Light, cozy tone. No gore, no real people or brands.
- "intro" sets the scene using only the given place, victim and crime details. It must not name \
any suspect or hint at who did it.
- "title" must not name any suspect.
- "reveal_template" is a short closing line that contains the literal text {CULPRIT_PLACEHOLDER} \
exactly where the guilty person's name belongs. Do not guess who that is.
- If "feedback" is not empty, it lists problems with your previous attempt. Fix every one."""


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


def story_facts(
    case: CaseFile,
    culprit_id: str,
    clues: Mapping[str, Clue],
    *,
    place: str | None = None,
    npc_name: str | None = None,
) -> StoryFacts:
    """Facts for the writer. `place` and `npc_name` default to what the case file implies."""
    e = case.entities
    names = {x.id: x.name for group in (e.suspects, e.rooms, e.items) for x in group}
    names |= {t.id: t.label for t in e.times}
    if place is None:
        place = case.story.title.split(" at ", 1)[-1]
    if npc_name is None:
        npc_name = next((c.speaker_name for c in case.clues if c.speaker == "npc"), "")
    culprit_name = names[culprit_id]
    return StoryFacts(
        theme=case.setting.theme,
        place=place,
        victim=case.crime.victim,
        npc_name=npc_name,
        crime_room=names[case.crime.room],
        crime_time=names[case.crime.time],
        crime_item=names[case.crime.item],
        suspects=[NamedId(id=s.id, name=s.name) for s in e.suspects],
        rooms=[NamedId(id=r.id, name=r.name) for r in e.rooms],
        times=[NamedId(id=t.id, name=t.label) for t in e.times],
        items=[NamedId(id=i.id, name=i.name) for i in e.items],
        clues=[
            ClueFact(
                id=c.id,
                speaker=c.speaker,
                speaker_name=c.speaker_name,
                type=c.type,
                args=c.args,
                meaning=c.text,
            )
            for c in case.clues
            if c.id in clues
        ],
        culprit_name=culprit_name,
    )


def build_story_prompt(facts: StoryFacts, feedback: list[str]) -> tuple[str, str]:
    """(system, user). The user message is JSON: {"facts": ..., "feedback": [...]}."""
    user = json.dumps(
        {"facts": facts.model_dump(mode="json"), "feedback": feedback}, ensure_ascii=False
    )
    return STORY_SYSTEM, user


def parse_story(text: str) -> StoryOutput:
    """Parse the model reply (tolerating a markdown code fence). Raises ValueError."""
    data = extract_json(text)
    if not isinstance(data, dict):
        raise ValueError("story reply is not a JSON object")
    return StoryOutput.model_validate(data)


def _names_culprit(text: str, culprit_name: str) -> bool:
    return any(
        re.search(rf"\b{re.escape(part)}\b", text, re.IGNORECASE) for part in culprit_name.split()
    )


def check_story(facts: StoryFacts, output: StoryOutput) -> list[str]:
    """Structural problems, empty if the story is acceptable. Pure and offline.

    Messages go back to the writer as feedback, so they must never reveal the culprit."""
    problems: list[str] = []
    if not output.title.strip():
        problems.append("title is empty")
    if not output.intro.strip():
        problems.append("intro is empty")
    for field, text in (("title", output.title), ("intro", output.intro)):
        if _names_culprit(text, facts.culprit_name):
            problems.append(f"{field} must not name any suspect or hint at who did it")
    if CULPRIT_PLACEHOLDER not in output.reveal_template:
        problems.append(f"reveal_template must contain the literal text {CULPRIT_PLACEHOLDER}")

    expected = {c.id: c for c in facts.clues}
    counts = Counter(t.clue_id for t in output.testimonies)
    for clue_id in expected:
        if counts[clue_id] == 0:
            problems.append(f"clue {clue_id}: no testimony was written")
        elif counts[clue_id] > 1:
            problems.append(f"clue {clue_id}: written {counts[clue_id]} times, need exactly one")
    for testimony in output.testimonies:
        clue = expected.get(testimony.clue_id)
        if clue is None:
            problems.append(f"clue {testimony.clue_id}: not a known clue id")
            continue
        if testimony.speaker != clue.speaker:
            problems.append(
                f"clue {clue.id}: speaker must be {clue.speaker}, not {testimony.speaker}"
            )
        words = len(testimony.text.split())
        if words == 0:
            problems.append(f"clue {clue.id}: testimony is empty")
        elif words > MAX_TESTIMONY_WORDS:
            problems.append(
                f"clue {clue.id}: testimony has {words} words, the limit is {MAX_TESTIMONY_WORDS}"
            )
    return problems


def write_story(
    facts: StoryFacts, clues: Mapping[str, Clue], llm: LLMClient
) -> StoryResult:
    """Write, check, round-trip verify; retry up to MAX_STORY_ATTEMPTS, else report failure."""
    from .verify import round_trip  # local import: verify depends on this module

    feedback: list[str] = []
    problems: list[str] = []
    for attempt in range(1, MAX_STORY_ATTEMPTS + 1):
        system, user = build_story_prompt(facts, feedback)
        try:
            reply = llm.complete(system, user)
        except LLMError as exc:
            problems = [f"attempt {attempt}: writer unavailable: {exc}"]
            continue
        try:
            output = parse_story(reply.text)
        except ValueError as exc:
            feedback = problems = [f"the reply was not a valid story JSON object ({exc})"]
            continue
        found = check_story(facts, output)
        if found:
            feedback = problems = found
            continue
        try:
            drifted = round_trip(facts, clues, output.testimonies, llm)
        except LLMError as exc:
            problems = [f"attempt {attempt}: verifier unavailable: {exc}"]
            continue
        if drifted:
            meanings = {c.id: c.meaning for c in facts.clues}
            feedback = problems = [
                f"clue {cid}: the testimony does not state exactly this and nothing else: "
                f"{meanings.get(cid, 'unknown clue')}"
                for cid in drifted
            ]
            continue
        return StoryResult(
            story=output, source="llm", attempts=attempt, model=reply.model, problems=[]
        )
    return StoryResult(
        story=None, source="template", attempts=MAX_STORY_ATTEMPTS, model=None, problems=problems
    )
