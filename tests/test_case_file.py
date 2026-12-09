from __future__ import annotations

import hashlib
import json
from datetime import date

import pytest

from dailycase.difficulty import provisional_score
from dailycase.generate import ANSWER_SALT, build_case, case_number, generate_formal
from dailycase.schema import CaseFile
from dailycase.settings import load_settings

SETTINGS = load_settings()
DAY = date(2026, 12, 9)
SEEDS = range(8)

TOP_KEYS = {
    "id", "number", "seed", "difficulty", "setting", "entities", "crime", "rules", "story",
    "clues", "answer_salt", "answer_hash", "meta",
}  # fmt: skip
CLUE_KEYS = {"id", "role", "type", "args", "speaker", "speaker_name", "text"}


def _case(seed: int):
    return build_case(seed, DAY, SETTINGS)


def test_top_level_keys_match_spec_section_6_exactly() -> None:
    case, solution = _case(1)
    dumped = json.loads(case.model_dump_json())
    assert set(dumped) == TOP_KEYS
    assert set(dumped["difficulty"]) == {"tier", "score", "method"}
    assert set(dumped["setting"]) == {"theme", "title"}
    assert set(dumped["entities"]) == {"suspects", "rooms", "times", "items"}
    assert set(dumped["crime"]) == {"room", "time", "item", "victim"}
    assert set(dumped["story"]) == {"title", "intro"}
    assert set(dumped["meta"]) == {"story_source", "story_attempts", "model", "generated_at"}
    assert all(set(c) == CLUE_KEYS for c in dumped["clues"])
    assert set(json.loads(solution.model_dump_json())) == {"culprit", "eliminations", "reveal"}


@pytest.mark.parametrize("seed", SEEDS)
def test_case_round_trips_through_the_schema(seed: int) -> None:
    case, _ = _case(seed)
    assert CaseFile.model_validate_json(case.model_dump_json()) == case


@pytest.mark.parametrize("seed", SEEDS)
def test_same_seed_gives_identical_case_and_solution(seed: int) -> None:
    a, b = _case(seed), _case(seed)
    assert a[0].model_dump_json() == b[0].model_dump_json()
    assert a[1].model_dump_json() == b[1].model_dump_json()


def test_different_seeds_give_different_cases() -> None:
    assert len({_case(s)[0].model_dump_json() for s in range(6)}) == 6


def test_identity_fields() -> None:
    case, _ = _case(3)
    assert case.id == "2026-12-09"
    assert case.number == case_number(DAY) == 2
    assert case.seed == 3
    assert case.answer_salt == ANSWER_SALT
    assert case.meta.story_source == "template"
    assert case.meta.story_attempts == 0
    assert case.meta.model is None
    assert case.meta.generated_at == "2026-12-09T00:00:00Z"


@pytest.mark.parametrize("seed", SEEDS)
def test_entities_have_the_spec_shape(seed: int) -> None:
    e = _case(seed)[0].entities
    assert [s.id for s in e.suspects] == [f"s{i}" for i in range(1, 7)]
    assert [r.id for r in e.rooms] == [f"r{i}" for i in range(1, 7)]
    assert [t.id for t in e.times] == ["t1", "t2", "t3"]
    assert [i.id for i in e.items] == [f"i{i}" for i in range(1, 7)]
    for s in e.suspects:
        assert s.initials == "".join(w[0] for w in s.name.split()[:2]).upper()
        assert s.name.startswith(s.short)
        assert 0 <= s.hue < 360
    assert len({s.hue for s in e.suspects}) == 6
    assert len({s.name for s in e.suspects}) == 6


@pytest.mark.parametrize("seed", SEEDS)
def test_clues_are_numbered_and_roles_match_the_formal_case(seed: int) -> None:
    case, _ = _case(seed)
    f = generate_formal(seed)
    assert [c.id for c in case.clues] == [f"c{i}" for i in range(1, len(case.clues) + 1)]
    assert sum(c.role == "core" for c in case.clues) == len(f.core)
    assert sum(c.role == "herring" for c in case.clues) == len(f.herrings)


@pytest.mark.parametrize("seed", SEEDS)
def test_clue_args_use_string_ids_and_type_names_from_the_spec(seed: int) -> None:
    case, _ = _case(seed)
    ids = {
        x.id
        for group in (case.entities.suspects, case.entities.rooms, case.entities.times,
                      case.entities.items)
        for x in group
    }  # fmt: skip
    for c in case.clues:
        assert c.type in {
            "AT", "NOT_AT", "TOGETHER", "APART", "CARRIES", "NOT_CARRIES", "WITH_CARRIER", "COUNT",
        }  # fmt: skip
        for key, value in c.args.items():
            if key == "n":
                assert isinstance(value, int)
            else:
                assert value in ids, f"{c.id}: {key}={value!r}"


@pytest.mark.parametrize("seed", SEEDS)
def test_speakers_are_valid_and_never_the_subject(seed: int) -> None:
    case, _ = _case(seed)
    names = {s.id: s.name for s in case.entities.suspects}
    for c in case.clues:
        subjects = {v for k, v in c.args.items() if k in ("s", "s1", "s2")}
        if c.type == "COUNT":
            assert c.speaker == "npc", f"{c.id}: COUNT needs an npc witness"
            assert c.speaker_name.strip()
        else:
            assert c.speaker in names, f"{c.id}: speaker {c.speaker!r}"
            assert c.speaker_name == names[c.speaker]
            assert c.speaker not in subjects, f"{c.id}: speaks about themself"
        assert c.text.strip()


@pytest.mark.parametrize("seed", SEEDS)
def test_clue_text_states_the_clue_and_names_come_from_entities(seed: int) -> None:
    case, _ = _case(seed)
    rooms = {r.id: r.name for r in case.entities.rooms}
    times = {t.id: t.label for t in case.entities.times}
    for c in case.clues:
        if "r" in c.args:
            assert rooms[str(c.args["r"])] in c.text, c.id
        if "t" in c.args:
            assert times[str(c.args["t"])] in c.text, c.id


@pytest.mark.parametrize("seed", SEEDS)
def test_answer_hash_and_solution(seed: int) -> None:
    case, solution = _case(seed)
    f = generate_formal(seed)
    assert solution.culprit == f.scenario.culprit
    expected = hashlib.sha256((ANSWER_SALT + solution.culprit).encode()).hexdigest()
    assert case.answer_hash == expected
    clue_ids = {c.id for c in case.clues if c.role == "core"}
    assert set(solution.eliminations) == {s.id for s in case.entities.suspects} - {solution.culprit}
    for suspect, ids in solution.eliminations.items():
        assert ids and set(ids) <= clue_ids, f"{suspect}: {ids}"
        assert ids == sorted(ids, key=lambda i: int(i[1:]))
    culprit_name = next(s.name for s in case.entities.suspects if s.id == solution.culprit)
    assert culprit_name in solution.reveal


@pytest.mark.parametrize("seed", SEEDS)
def test_story_never_names_the_culprit(seed: int) -> None:
    case, solution = _case(seed)
    culprit = next(s for s in case.entities.suspects if s.id == solution.culprit)
    text = f"{case.story.title} {case.story.intro}".lower()
    assert case.story.title.strip() and case.story.intro.strip()
    for part in culprit.name.split():
        assert part.lower() not in text, f"story names the culprit ({part!r})"


@pytest.mark.parametrize("seed", SEEDS)
def test_rules_are_four_plain_sentences_with_the_crime_facts(seed: int) -> None:
    case, _ = _case(seed)
    assert len(case.rules) == 4
    rooms = {r.id: r.name for r in case.entities.rooms}
    times = {t.id: t.label for t in case.entities.times}
    items = {i.id: i.name for i in case.entities.items}
    assert rooms[case.crime.room] in case.rules[2]
    assert times[case.crime.time] in case.rules[2]
    assert items[case.crime.item].lower() in case.rules[2].lower()
    assert case.crime.victim.strip()


@pytest.mark.parametrize("seed", SEEDS)
def test_difficulty_is_the_provisional_score_of_the_core(seed: int) -> None:
    case, _ = _case(seed)
    f = generate_formal(seed)
    assert case.difficulty.method == "provisional"
    assert case.difficulty.score == provisional_score(f.core)


def test_theme_rotates_with_the_seed() -> None:
    themes = {_case(s)[0].setting.theme for s in range(20)}
    assert len(themes) >= 2
