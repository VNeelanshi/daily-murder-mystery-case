from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from dailycase.generate import build_case, main
from dailycase.llm import FakeLLM, LLMError
from dailycase.publish import publish_days
from dailycase.schema import CaseFile
from dailycase.story import STORY_SYSTEM
from story_helpers import DAY, SETTINGS, culprit_of, extraction_json, perfect_handler

SEEDS = (1, 2, 3)


def formal_view(case: CaseFile, solution) -> dict:
    """Every field the solver or generator decided; prose and story metadata are excluded."""
    return {
        "id": case.id,
        "number": case.number,
        "seed": case.seed,
        "difficulty": case.difficulty.model_dump(),
        "entities": case.entities.model_dump(),
        "crime": case.crime.model_dump(),
        "rules": case.rules,
        "clues": [
            {k: v for k, v in c.model_dump().items() if k != "text"} for c in case.clues
        ],
        "answer_hash": case.answer_hash,
        "answer_salt": case.answer_salt,
        "culprit": solution.culprit,
        "eliminations": solution.eliminations,
    }


@pytest.mark.parametrize("seed", SEEDS)
def test_llm_story_replaces_prose_and_records_provenance(seed: int) -> None:
    llm = FakeLLM(handler=perfect_handler(), model="writer-x")
    case, solution = build_case(seed, DAY, SETTINGS, llm)
    assert (case.meta.story_source, case.meta.story_attempts, case.meta.model) == (
        "llm",
        1,
        "writer-x",
    )
    assert all(c.text.startswith("Word is that ") for c in case.clues)
    assert case.story.title.startswith("Trouble at ")
    assert case.setting.title == case.story.title
    culprit = culprit_of(case, solution)
    assert solution.reveal == f"{culprit.name} was holding it all along."
    assert CaseFile.model_validate_json(case.model_dump_json()) == case


@pytest.mark.parametrize("seed", SEEDS)
def test_llm_cannot_change_any_formal_fact(seed: int) -> None:
    plain = formal_view(*build_case(seed, DAY, SETTINGS))
    with_llm = formal_view(
        *build_case(seed, DAY, SETTINGS, FakeLLM(handler=perfect_handler()))
    )
    assert with_llm == plain


def test_writer_is_given_every_clue_exactly_once_and_no_culprit() -> None:
    llm = FakeLLM(handler=perfect_handler())
    case, _ = build_case(1, DAY, SETTINGS, llm)
    system, user = llm.calls[0]
    assert system == STORY_SYSTEM
    ids = [c["id"] for c in json.loads(user)["facts"]["clues"]]
    assert ids == [c.id for c in case.clues]
    assert "culprit" not in user.lower()


def test_fallback_after_three_failures_keeps_the_template_prose() -> None:
    template_case, template_solution = build_case(1, DAY, SETTINGS)
    case, solution = build_case(1, DAY, SETTINGS, FakeLLM([LLMError("down")] * 3))
    assert (case.meta.story_source, case.meta.story_attempts, case.meta.model) == (
        "template",
        3,
        None,
    )
    assert [c.text for c in case.clues] == [c.text for c in template_case.clues]
    assert (case.story, solution.reveal) == (template_case.story, template_solution.reveal)
    assert formal_view(case, solution) == formal_view(template_case, template_solution)


def test_unfaithful_extractor_forces_the_template_fallback() -> None:
    writer = perfect_handler()

    def handler(system: str, user: str) -> str:
        if system == STORY_SYSTEM:
            return writer(system, user)
        testimonies = json.loads(user)["testimonies"]
        return extraction_json({t["clue_id"]: [] for t in testimonies})  # extracts nothing

    case, _ = build_case(1, DAY, SETTINGS, FakeLLM(handler=handler))
    assert (case.meta.story_source, case.meta.story_attempts) == ("template", 3)


def test_same_llm_replies_give_identical_files() -> None:
    a = build_case(2, DAY, SETTINGS, FakeLLM(handler=perfect_handler()))
    b = build_case(2, DAY, SETTINGS, FakeLLM(handler=perfect_handler()))
    assert a[0].model_dump_json() == b[0].model_dump_json()
    assert a[1].model_dump_json() == b[1].model_dump_json()


def test_publish_passes_the_llm_through(tmp_path: Path) -> None:
    llm = FakeLLM(handler=perfect_handler())
    publish_days(date(2026, 12, 9), 1, tmp_path, SETTINGS, llm)
    written = json.loads((tmp_path / "2026-12-09.json").read_text(encoding="utf-8"))
    assert written["meta"]["story_source"] == "llm"


def test_cli_with_llm_flag_uses_the_given_client(tmp_path: Path) -> None:
    llm = FakeLLM(handler=perfect_handler())
    out = tmp_path / "cases"
    argv = ["--days", "1", "--start", "2026-12-09", "--out", str(out), "--llm"]
    assert main(argv, llm_override=llm) == 0
    written = json.loads((out / "2026-12-09.json").read_text(encoding="utf-8"))
    assert written["meta"]["story_source"] == "llm"


def test_cli_without_the_flag_never_touches_an_llm(tmp_path: Path) -> None:
    llm = FakeLLM([])
    out = tmp_path / "cases"
    assert main(["--days", "1", "--start", "2026-12-09", "--out", str(out)], llm_override=llm) == 0
    assert llm.calls == []
    written = json.loads((out / "2026-12-09.json").read_text(encoding="utf-8"))
    assert written["meta"]["story_source"] == "template"


def test_cli_llm_flag_without_usable_providers_fails_before_writing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("UNSET_TEST_KEY_XYZ", raising=False)
    config = tmp_path / "llm.json"
    config.write_text(
        json.dumps(
            {
                "providers": [
                    {
                        "name": "t",
                        "base_url": "https://t.test/v1",
                        "api_key_env": "UNSET_TEST_KEY_XYZ",
                        "model": "m",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    out = tmp_path / "cases"
    argv = ["--days", "1", "--start", "2026-12-09", "--out", str(out), "--llm"]
    argv += ["--llm-config", str(config)]
    with pytest.raises(SystemExit):
        main(argv)
    assert "no usable" in capsys.readouterr().err.lower()
    assert not out.exists() or not list(out.glob("*.json"))
