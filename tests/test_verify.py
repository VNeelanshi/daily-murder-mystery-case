from __future__ import annotations

import json

import pytest

from dailycase.clues import Together
from dailycase.llm import FakeLLM, LLMError
from dailycase.story import Testimony
from dailycase.verify import (
    EXTRACT_SYSTEM,
    build_extraction_prompt,
    find_drift,
    parse_extraction,
    round_trip,
)
from story_helpers import clue_map, extraction_json, facts_for, faithful_extraction, template_case


def setup(seed: int = 1):
    case, solution = template_case(seed)
    testimonies = [Testimony(clue_id=c.id, speaker=c.speaker, text=f"T-{c.id}") for c in case.clues]
    return case, solution, facts_for(case, solution), clue_map(case), testimonies


# Prompt privacy --------------------------------------------------------------------------


def test_extractor_sees_only_entities_and_testimony_texts() -> None:
    case, _, facts, _, testimonies = setup()
    system, user = build_extraction_prompt(facts, testimonies)
    assert system == EXTRACT_SYSTEM
    payload = json.loads(user)
    assert set(payload) == {"entities", "testimonies"}
    assert set(payload["entities"]) == {"suspects", "rooms", "times", "items"}
    assert payload["testimonies"] == [{"clue_id": t.clue_id, "text": t.text} for t in testimonies]
    assert [s["id"] for s in payload["entities"]["suspects"]] == [
        s.id for s in case.entities.suspects
    ]


def test_extractor_prompt_leaks_no_original_clue_or_culprit() -> None:
    _, _, facts, _, testimonies = setup()
    _, user = build_extraction_prompt(facts, testimonies)
    lowered = user.lower()
    for clue in facts.clues:
        assert clue.meaning not in user, f"{clue.id}: original wording leaked"
    for word in ("culprit", "herring", "speaker"):
        assert word not in lowered, f"prompt mentions {word!r}"


# parse_extraction ------------------------------------------------------------------------


def test_parse_reads_clues_by_id() -> None:
    case, _, _, originals, _ = setup()
    parsed = parse_extraction(extraction_json(faithful_extraction(case)))
    assert set(parsed) == set(originals)
    for cid, clues in parsed.items():
        assert [c.normalize() for c in clues] == [originals[cid].normalize()]


def test_parse_tolerates_a_code_fence() -> None:
    case, _, _, originals, _ = setup()
    raw = extraction_json(faithful_extraction(case))
    assert set(parse_extraction(f"```json\n{raw}\n```")) == set(originals)


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "not json",
        '{"extractions": "nope"}',
        '{"extractions": [{"clue_id": "c1", "clues": [{"type": "TELEPORT"}]}]}',
        '{"extractions": [{"clue_id": "c1", "clues": [{"type": "AT", "s": "s1"}]}]}',
    ],
)
def test_parse_rejects_malformed_or_invalid_clues(bad: str) -> None:
    with pytest.raises(ValueError):
        parse_extraction(bad)


# find_drift (AC6: exact normalized match only) -------------------------------------------


def test_exact_match_has_no_drift() -> None:
    case, _, _, originals, _ = setup()
    assert find_drift(originals, parse_extraction(extraction_json(faithful_extraction(case)))) == []


def test_changed_argument_is_drift() -> None:
    case, _, _, originals, _ = setup()
    extracted = faithful_extraction(case)
    victim = next(c for c in case.clues if "r" in c.args)
    other_room = next(r.id for r in case.entities.rooms if r.id != victim.args["r"])
    extracted[victim.id] = [{"type": victim.type, **{**victim.args, "r": other_room}}]
    assert find_drift(originals, parse_extraction(extraction_json(extracted))) == [victim.id]


def test_changed_type_is_drift() -> None:
    case, _, _, originals, _ = setup()
    target = next(c for c in case.clues if c.type in ("AT", "NOT_AT"))
    flipped = "NOT_AT" if target.type == "AT" else "AT"
    extracted = faithful_extraction(case)
    extracted[target.id] = [{"type": flipped, **target.args}]
    assert find_drift(originals, parse_extraction(extraction_json(extracted))) == [target.id]


def test_two_clues_in_one_testimony_is_drift() -> None:
    case, _, _, originals, _ = setup()
    extracted = faithful_extraction(case)
    first = case.clues[0]
    extracted[first.id] = [*extracted[first.id], *extracted[case.clues[1].id]]
    assert find_drift(originals, parse_extraction(extraction_json(extracted))) == [first.id]


def test_zero_clues_and_missing_testimonies_are_drift() -> None:
    case, _, _, originals, _ = setup()
    extracted = faithful_extraction(case)
    extracted[case.clues[0].id] = []
    del extracted[case.clues[1].id]
    drift = find_drift(originals, parse_extraction(extraction_json(extracted)))
    assert drift == [case.clues[0].id, case.clues[1].id]


def test_extra_unknown_clue_ids_are_drift_too() -> None:
    case, _, _, originals, _ = setup()
    extracted = faithful_extraction(case)
    extracted["c99"] = [{"type": "COUNT", "r": "r1", "t": "t1", "n": 1}]
    assert "c99" in find_drift(originals, parse_extraction(extraction_json(extracted)))


def test_symmetric_pair_order_is_not_drift() -> None:
    original = {"c1": Together(s1="s1", s2="s2", t="t1")}
    flipped = {"c1": [Together(s1="s2", s2="s1", t="t1")]}
    assert find_drift(original, flipped) == []


def test_drift_is_reported_in_clue_order() -> None:
    case, _, _, originals, _ = setup()
    assert find_drift(originals, {}) == [c.id for c in case.clues]


# round_trip ------------------------------------------------------------------------------


def test_round_trip_returns_no_drift_for_a_faithful_extractor() -> None:
    case, _, facts, originals, testimonies = setup()
    llm = FakeLLM([extraction_json(faithful_extraction(case))])
    assert round_trip(facts, originals, testimonies, llm) == []
    assert llm.calls[0][0] == EXTRACT_SYSTEM


def test_round_trip_reports_every_id_when_the_reply_is_unusable() -> None:
    case, _, facts, originals, testimonies = setup()
    assert round_trip(facts, originals, testimonies, FakeLLM(["I cannot help"])) == [
        c.id for c in case.clues
    ]


def test_round_trip_propagates_provider_failure_as_an_error() -> None:
    _, _, facts, originals, testimonies = setup()
    with pytest.raises(LLMError):
        round_trip(facts, originals, testimonies, FakeLLM([LLMError("down")]))
