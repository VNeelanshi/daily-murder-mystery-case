from __future__ import annotations

import json

import pytest
from story_helpers import (
    clue_map,
    culprit_of,
    facts_for,
    good_output,
    template_case,
)

from dailycase.story import (
    MAX_TESTIMONY_WORDS,
    StoryOutput,
    Testimony,
    build_story_prompt,
    check_story,
    parse_story,
)

SEEDS = range(4)


def setup(seed: int = 1):
    case, solution = template_case(seed)
    return case, solution, facts_for(case, solution), good_output(case, solution)


# Facts and prompt ------------------------------------------------------------------------


@pytest.mark.parametrize("seed", SEEDS)
def test_facts_cover_every_clue_with_its_template_meaning(seed: int) -> None:
    case, solution, facts, _ = setup(seed)
    assert [c.id for c in facts.clues] == [c.id for c in case.clues]
    for fact, clue in zip(facts.clues, case.clues, strict=True):
        assert (fact.speaker, fact.type, fact.args) == (clue.speaker, clue.type, clue.args)
        assert fact.meaning == clue.text
    assert facts.culprit_name == culprit_of(case, solution).name


def test_prompt_never_labels_or_names_the_culprit() -> None:
    case, solution, facts, _ = setup()
    system, user = build_story_prompt(facts, [])
    payload = json.loads(user)
    assert set(payload) == {"facts", "feedback"}
    assert "culprit" not in user.lower()
    assert "culprit_name" not in payload["facts"]
    for clue in payload["facts"]["clues"]:  # no role field: core vs herring stays hidden
        assert set(clue) == {"id", "speaker", "speaker_name", "type", "args", "meaning"}
    assert system.strip()


def test_prompt_carries_feedback_for_retries() -> None:
    _, _, facts, _ = setup()
    _, user = build_story_prompt(facts, ["c2 drifted", "c5 drifted"])
    assert json.loads(user)["feedback"] == ["c2 drifted", "c5 drifted"]


# parse_story -----------------------------------------------------------------------------


def test_parse_accepts_plain_and_fenced_json() -> None:
    _, _, _, output = setup()
    raw = output.model_dump_json()
    assert parse_story(raw) == output
    assert parse_story(f"```json\n{raw}\n```") == output
    assert parse_story(f"Here you go:\n```\n{raw}\n```\nEnjoy!") == output


@pytest.mark.parametrize("bad", ["", "not json", "[1, 2]", '{"title": "only a title"}'])
def test_parse_rejects_unusable_replies(bad: str) -> None:
    with pytest.raises(ValueError):
        parse_story(bad)


# check_story: acceptance and each rejection ----------------------------------------------


@pytest.mark.parametrize("seed", SEEDS)
def test_a_faithful_story_passes(seed: int) -> None:
    _, _, facts, output = setup(seed)
    assert check_story(facts, output) == []


def replace(output: StoryOutput, **changes) -> StoryOutput:
    return output.model_copy(update=changes)


def test_missing_clue_id_is_rejected() -> None:
    _, _, facts, output = setup()
    problems = check_story(facts, replace(output, testimonies=output.testimonies[1:]))
    assert any(output.testimonies[0].clue_id in p for p in problems)


def test_duplicate_clue_id_is_rejected() -> None:
    _, _, facts, output = setup()
    doubled = [*output.testimonies, output.testimonies[0]]
    problems = check_story(facts, replace(output, testimonies=doubled))
    assert any(output.testimonies[0].clue_id in p for p in problems)


def test_unknown_clue_id_is_rejected() -> None:
    _, _, facts, output = setup()
    extra = Testimony(clue_id="c99", speaker=output.testimonies[0].speaker, text="Invented.")
    problems = check_story(facts, replace(output, testimonies=[*output.testimonies, extra]))
    assert any("c99" in p for p in problems)


def test_changed_speaker_is_rejected() -> None:
    case, _, facts, output = setup()
    first = output.testimonies[0]
    other = next(s.id for s in case.entities.suspects if s.id != first.speaker)
    swapped = [first.model_copy(update={"speaker": other}), *output.testimonies[1:]]
    problems = check_story(facts, replace(output, testimonies=swapped))
    assert any(first.clue_id in p and "speaker" in p for p in problems)


def test_overlong_testimony_is_rejected() -> None:
    _, _, facts, output = setup()
    first = output.testimonies[0]
    long_text = " ".join(["word"] * (MAX_TESTIMONY_WORDS + 1))
    changed = [first.model_copy(update={"text": long_text}), *output.testimonies[1:]]
    problems = check_story(facts, replace(output, testimonies=changed))
    assert any(first.clue_id in p for p in problems)


def test_empty_testimony_is_rejected() -> None:
    _, _, facts, output = setup()
    first = output.testimonies[0]
    changed = [first.model_copy(update={"text": "  "}), *output.testimonies[1:]]
    assert check_story(facts, replace(output, testimonies=changed))


@pytest.mark.parametrize("field", ["intro", "title"])
@pytest.mark.parametrize("part", ["first", "last"])
def test_intro_or_title_naming_the_culprit_is_rejected(field: str, part: str) -> None:
    case, solution, facts, output = setup()
    names = culprit_of(case, solution).name.split()
    name = names[0] if part == "first" else names[-1]
    problems = check_story(facts, replace(output, **{field: f"Everyone suspected {name.upper()}."}))
    assert any(field in p for p in problems)


def test_culprit_name_inside_another_word_is_not_a_false_alarm() -> None:
    case, solution, facts, output = setup()
    last = culprit_of(case, solution).name.split()[-1].lower()
    harmless = replace(output, intro=f"The {last}ward corridor was quiet.")
    assert check_story(facts, harmless) == []


def test_reveal_must_keep_the_culprit_placeholder() -> None:
    _, _, facts, output = setup()
    problems = check_story(facts, replace(output, reveal_template="Somebody did it."))
    assert any("reveal" in p for p in problems)


def test_blank_title_or_intro_is_rejected() -> None:
    _, _, facts, output = setup()
    assert check_story(facts, replace(output, title=" "))
    assert check_story(facts, replace(output, intro=""))


def test_clue_map_helper_matches_the_case() -> None:
    case, _, _, _ = setup()
    assert set(clue_map(case)) == {c.id for c in case.clues}
