from __future__ import annotations

import json
from pathlib import Path

import pytest

import eval as eval_script  # scripts/eval.py (on pythonpath)
import playtest as playtest_script  # scripts/playtest.py
from dailycase.llm import FakeLLM
from dailycase.metrics import NOT_MEASURED, README_END, README_START, Metrics, PlaytestRow
from story_helpers import perfect_handler

README = f"# Title\n\nintro\n\n{README_START}\nold\n{README_END}\n\noutro\n"
DATES = ["2026-12-09", "2026-12-10", "2026-12-11"]


def make_cases_dir(tmp_path: Path, scores: dict[str, int]) -> Path:
    cases = tmp_path / "cases"
    cases.mkdir()
    for day, score in scores.items():
        (cases / f"{day}.json").write_text(
            json.dumps({"id": day, "difficulty": {"tier": "medium", "score": score}}),
            encoding="utf-8",
        )
    return cases


def make_results(tmp_path: Path, times: dict[str, list[int]]) -> Path:
    lines = ["tester,case_date,solve_seconds,accusations,fair"]
    for day, secs in times.items():
        lines += [f"t{i},{day},{s},1,yes" for i, s in enumerate(secs)]
    path = tmp_path / "results.csv"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


# playtest.py ----------------------------------------------------------------------------


def test_load_scores_reads_each_mentioned_case(tmp_path: Path) -> None:
    cases = make_cases_dir(tmp_path, dict(zip(DATES, [10, 15, 20], strict=True)))
    rows = [
        PlaytestRow(tester="a", case_date=DATES[0], solve_seconds=1, accusations=1, fair=True),
        PlaytestRow(tester="b", case_date=DATES[2], solve_seconds=1, accusations=1, fair=True),
    ]
    assert playtest_script.load_scores(rows, cases) == {DATES[0]: 10, DATES[2]: 20}


def test_load_scores_names_a_missing_case_file(tmp_path: Path) -> None:
    row = PlaytestRow(tester="a", case_date="2030-01-01", solve_seconds=1, accusations=1, fair=True)
    rows = [row]
    with pytest.raises(ValueError, match="2030-01-01"):
        playtest_script.load_scores(rows, make_cases_dir(tmp_path, {}))


def test_playtest_cli_prints_the_calibration(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cases = make_cases_dir(tmp_path, dict(zip(DATES, [10, 15, 20], strict=True)))
    results = make_results(
        tmp_path, {DATES[0]: [100, 120, 140], DATES[1]: [200, 220, 240], DATES[2]: [300, 320, 340]}
    )
    code = playtest_script.main(["--results", str(results), "--cases-dir", str(cases)])
    assert code == 0
    assert "1.00" in capsys.readouterr().out


def test_playtest_cli_with_no_rows_says_not_measured(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    results = make_results(tmp_path, {})
    assert playtest_script.main(["--results", str(results), "--cases-dir", str(tmp_path)]) == 0
    assert NOT_MEASURED in capsys.readouterr().out


# eval.py --------------------------------------------------------------------------------


def run_eval(tmp_path: Path, *extra: str, llm: FakeLLM | None = None, results: Path | None = None):
    readme = tmp_path / "README.md"
    readme.write_text(README, encoding="utf-8")
    metrics = tmp_path / "metrics.json"
    cases = tmp_path / "cases" if (tmp_path / "cases").exists() else make_cases_dir(tmp_path, {})
    results = results or make_results(tmp_path, {})
    argv = [
        "--seeds", "2", "--no-z3",
        "--metrics", str(metrics), "--readme", str(readme),
        "--playtest", str(results), "--cases-dir", str(cases),
        *extra,
    ]  # fmt: skip
    code = eval_script.main(argv, llm_override=llm)
    return code, Metrics.model_validate_json(metrics.read_text(encoding="utf-8")), readme


def test_eval_writes_metrics_json_and_updates_the_readme(tmp_path: Path) -> None:
    code, metrics, readme = run_eval(tmp_path, "--stories", "0")
    assert code == 0
    assert (metrics.generator.seeds, metrics.generator.generated) == (2, 2)
    assert metrics.generator.cross_checked is False
    assert metrics.stories is None
    text = readme.read_text(encoding="utf-8")
    assert "2/2 (100.0%)" in text
    assert text.startswith("# Title\n\nintro\n\n") and text.endswith("\n\noutro\n")


def test_eval_is_repeatable(tmp_path: Path) -> None:
    run_eval(tmp_path, "--stories", "0")
    first = (tmp_path / "README.md").read_text(encoding="utf-8")
    run_eval(tmp_path, "--stories", "0")
    assert (tmp_path / "README.md").read_text(encoding="utf-8") == first


def test_eval_measures_stories_when_an_llm_is_available(tmp_path: Path) -> None:
    llm = FakeLLM(handler=perfect_handler(), model="writer-x")
    _, metrics, readme = run_eval(tmp_path, "--stories", "2", llm=llm)
    assert metrics.stories.cases == 2
    assert (metrics.stories.first_try, metrics.stories.fallback) == (2, 0)
    assert "2/2 (100.0%)" in readme.read_text(encoding="utf-8")


def test_eval_without_llm_flag_never_calls_the_model(tmp_path: Path) -> None:
    llm = FakeLLM([])
    _, metrics, _ = run_eval(tmp_path, "--stories", "2", "--no-llm", llm=llm)
    assert llm.calls == [] and metrics.stories is None


def test_eval_without_usable_providers_reports_stories_as_not_measured(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for var in ("GROQ_API_KEY", "GEMINI_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    code, metrics, readme = run_eval(tmp_path, "--stories", "2")
    assert code == 0 and metrics.stories is None
    assert NOT_MEASURED in readme.read_text(encoding="utf-8")


def test_eval_includes_calibration_when_there_is_enough_playtest_data(tmp_path: Path) -> None:
    make_cases_dir(tmp_path, dict(zip(DATES, [10, 15, 20], strict=True)))
    results = make_results(
        tmp_path, {DATES[0]: [100, 120, 140], DATES[1]: [200, 220, 240], DATES[2]: [300, 320, 340]}
    )
    _, metrics, _ = run_eval(tmp_path, "--stories", "0", results=results)
    assert metrics.calibration.spearman == pytest.approx(1.0)


def test_eval_rejects_a_readme_without_markers(tmp_path: Path) -> None:
    readme = tmp_path / "README.md"
    readme.write_text("no markers here", encoding="utf-8")
    with pytest.raises(ValueError, match="metrics"):
        eval_script.main(
            ["--seeds", "1", "--stories", "0", "--no-z3", "--metrics", str(tmp_path / "m.json"),
             "--readme", str(readme), "--playtest", str(make_results(tmp_path, {})),
             "--cases-dir", str(tmp_path)]
        )  # fmt: skip
