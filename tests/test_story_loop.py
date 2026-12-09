from __future__ import annotations

import json

from story_helpers import (
    clue_map,
    extraction_json,
    facts_for,
    faithful_extraction,
    good_output,
    template_case,
)

from dailycase.llm import FakeLLM, LLMError
from dailycase.story import MAX_STORY_ATTEMPTS, STORY_SYSTEM, write_story
from dailycase.verify import EXTRACT_SYSTEM


def setup():
    case, solution = template_case(1)
    good = good_output(case, solution)
    faithful = extraction_json(faithful_extraction(case))
    return case, solution, facts_for(case, solution), clue_map(case), good, faithful


def drifted_extraction(case) -> tuple[str, str]:
    target = case.clues[0]
    wrong = faithful_extraction(case)
    other_item = next(i.id for i in case.entities.items if i.id != target.args.get("i"))
    wrong[target.id] = [{"type": "CARRIES", "s": "s1", "i": other_item}]
    return extraction_json(wrong), target.id


def test_first_try_success() -> None:
    case, _, facts, clues, good, faithful = setup()
    llm = FakeLLM([good.model_dump_json(), faithful], model="writer-x")
    result = write_story(facts, clues, llm)
    assert (result.source, result.attempts, result.model) == ("llm", 1, "writer-x")
    assert result.story == good
    assert [system for system, _ in llm.calls] == [STORY_SYSTEM, EXTRACT_SYSTEM]
    assert json.loads(llm.calls[0][1])["feedback"] == []
    extractor_texts = [t["text"] for t in json.loads(llm.calls[1][1])["testimonies"]]
    assert extractor_texts == [t.text for t in good.testimonies]


def test_drift_triggers_a_rewrite_with_the_drifted_ids_as_feedback() -> None:
    case, _, facts, clues, good, faithful = setup()
    drifted, drifted_id = drifted_extraction(case)
    llm = FakeLLM([good.model_dump_json(), drifted, good.model_dump_json(), faithful])
    result = write_story(facts, clues, llm)
    assert (result.source, result.attempts) == ("llm", 2)
    feedback = json.loads(llm.calls[2][1])["feedback"]
    assert any(drifted_id in line for line in feedback)


def test_structure_failure_skips_the_extractor_and_feeds_back_the_problem() -> None:
    case, _, facts, clues, good, faithful = setup()
    missing = good.model_copy(update={"testimonies": good.testimonies[1:]})
    llm = FakeLLM([missing.model_dump_json(), good.model_dump_json(), faithful])
    result = write_story(facts, clues, llm)
    assert result.attempts == 2
    assert [s for s, _ in llm.calls] == [STORY_SYSTEM, STORY_SYSTEM, EXTRACT_SYSTEM]
    feedback = json.loads(llm.calls[1][1])["feedback"]
    assert any(good.testimonies[0].clue_id in line for line in feedback)


def test_changed_speaker_is_never_accepted() -> None:
    case, _, facts, clues, good, faithful = setup()
    first = good.testimonies[0]
    other = next(s.id for s in case.entities.suspects if s.id != first.speaker)
    swapped = good.model_copy(
        update={"testimonies": [first.model_copy(update={"speaker": other}), *good.testimonies[1:]]}
    )
    llm = FakeLLM([swapped.model_dump_json(), good.model_dump_json(), faithful])
    result = write_story(facts, clues, llm)
    assert result.attempts == 2 and result.story == good


def test_three_failures_report_failure_after_exactly_three_attempts() -> None:
    case, _, facts, clues, good, _ = setup()
    missing = good.model_copy(update={"testimonies": good.testimonies[1:]})
    drifted, _ = drifted_extraction(case)
    llm = FakeLLM(["not json at all", missing.model_dump_json(), good.model_dump_json(), drifted])
    result = write_story(facts, clues, llm)
    assert (result.source, result.attempts, result.model, result.story) == (
        "template",
        3,
        None,
        None,
    )
    assert result.problems
    assert len(llm.calls) == 4  # extractor ran only on the one story that passed the checks


def test_attempts_never_exceed_the_cap() -> None:
    _, _, facts, clues, _, _ = setup()
    llm = FakeLLM(["nope"] * 10)
    result = write_story(facts, clues, llm)
    assert result.attempts == MAX_STORY_ATTEMPTS == len(llm.calls)


def test_provider_outage_counts_as_attempts_and_still_falls_back() -> None:
    _, _, facts, clues, _, _ = setup()
    llm = FakeLLM([LLMError("all providers down")] * 3)
    result = write_story(facts, clues, llm)
    assert (result.source, result.attempts, result.story) == ("template", 3, None)
    assert any("all providers down" in p for p in result.problems)


def test_extractor_outage_costs_an_attempt_but_recovery_is_possible() -> None:
    _, _, facts, clues, good, faithful = setup()
    llm = FakeLLM([good.model_dump_json(), LLMError("flaky"), good.model_dump_json(), faithful])
    result = write_story(facts, clues, llm)
    assert (result.source, result.attempts) == ("llm", 2)


def test_intro_naming_the_culprit_is_rejected_even_if_round_trip_would_pass() -> None:
    case, solution, facts, clues, good, faithful = setup()
    culprit = next(s for s in case.entities.suspects if s.id == solution.culprit)
    leaky = good.model_copy(update={"intro": f"Surely it was {culprit.short}."})
    llm = FakeLLM([leaky.model_dump_json(), good.model_dump_json(), faithful])
    result = write_story(facts, clues, llm)
    assert result.attempts == 2 and result.story == good
