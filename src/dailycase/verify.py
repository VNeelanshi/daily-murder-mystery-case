from __future__ import annotations

import json
from collections.abc import Mapping, Sequence

from pydantic import TypeAdapter

from .clues import Clue
from .llm import LLMClient, extract_json
from .story import StoryFacts, Testimony

CLUE_ADAPTER: TypeAdapter[Clue] = TypeAdapter(Clue)

EXTRACT_SYSTEM = """You convert witness testimonies into formal clues. You are given lists of \
entities (each with an id and a name) and testimonies (each with a clue_id and some text).

Reply with ONE JSON object and nothing else:
{"extractions": [{"clue_id": str, "clues": [ <clue>, ... ]}]}

Return one entry per testimony, using that testimony's clue_id. Each <clue> uses entity ids, \
never names, and is one of:
- {"type": "AT", "s": suspect, "r": room, "t": time}          suspect was in room at time
- {"type": "NOT_AT", "s": suspect, "r": room, "t": time}      suspect was not in room at time
- {"type": "TOGETHER", "s1": suspect, "s2": suspect, "t": time}   same room at time
- {"type": "APART", "s1": suspect, "s2": suspect, "t": time}      different rooms at time
- {"type": "CARRIES", "s": suspect, "i": item}                suspect carried the item
- {"type": "NOT_CARRIES", "s": suspect, "i": item}            suspect did not carry the item
- {"type": "WITH_CARRIER", "s": suspect, "i": item, "t": time}  suspect was in the same room \
as whoever carried the item at time
- {"type": "COUNT", "r": room, "t": time, "n": integer}       exactly n suspects in room at time

Extract only what the text literally states. If a testimony states two facts, return both clues. \
If it states none, return an empty list. Do not infer or guess."""


def build_extraction_prompt(
    facts: StoryFacts, testimonies: Sequence[Testimony]
) -> tuple[str, str]:
    """(system, user). The user message is JSON with only the entity lists and the testimony
    texts: never the original clues, roles, speakers' intent, or the culprit."""
    payload = {
        "entities": {
            "suspects": [x.model_dump() for x in facts.suspects],
            "rooms": [x.model_dump() for x in facts.rooms],
            "times": [x.model_dump() for x in facts.times],
            "items": [x.model_dump() for x in facts.items],
        },
        "testimonies": [{"clue_id": t.clue_id, "text": t.text} for t in testimonies],
    }
    return EXTRACT_SYSTEM, json.dumps(payload, ensure_ascii=False)


def parse_extraction(text: str) -> dict[str, list[Clue]]:
    """clue_id -> clues the extractor found in that testimony. Raises ValueError if malformed."""
    data = extract_json(text)
    if not isinstance(data, dict) or not isinstance(data.get("extractions"), list):
        raise ValueError('extractor reply must be {"extractions": [...]}')
    result: dict[str, list[Clue]] = {}
    for entry in data["extractions"]:
        if not isinstance(entry, dict) or not isinstance(entry.get("clue_id"), str):
            raise ValueError("each extraction needs a string clue_id")
        raw_clues = entry.get("clues")
        if not isinstance(raw_clues, list):
            raise ValueError(f"extraction for {entry['clue_id']} needs a clues list")
        result.setdefault(entry["clue_id"], []).extend(
            CLUE_ADAPTER.validate_python(raw) for raw in raw_clues
        )
    return result


def find_drift(original: Mapping[str, Clue], extracted: Mapping[str, list[Clue]]) -> list[str]:
    """Clue ids whose extraction is not exactly the original clue (compared by normalize())."""
    drifted = [
        clue_id
        for clue_id, clue in original.items()
        if not (
            len(extracted.get(clue_id, [])) == 1
            and extracted[clue_id][0].normalize() == clue.normalize()
        )
    ]
    drifted += sorted(clue_id for clue_id in extracted if clue_id not in original)
    return drifted


def round_trip(
    facts: StoryFacts,
    original: Mapping[str, Clue],
    testimonies: Sequence[Testimony],
    llm: LLMClient,
) -> list[str]:
    """Drifted clue ids; every id counts as drifted if the extractor reply is unusable."""
    system, user = build_extraction_prompt(facts, testimonies)
    reply = llm.complete(system, user)  # an LLMError here is the caller's to handle
    try:
        extracted = parse_extraction(reply.text)
    except ValueError:
        return list(original)
    return find_drift(original, extracted)
