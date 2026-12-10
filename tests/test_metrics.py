from __future__ import annotations

from pathlib import Path

import pytest

from dailycase import metrics
from dailycase.generate import GenerationError, generate_formal
from dailycase.llm import FakeLLM, LLMError, LLMResult, MeteredLLM
from dailycase.metrics import (
    NOT_MEASURED,
    README_END,
    README_START,
    CalibrationReport,
    GeneratorReport,
    Metrics,
    PlaytestRow,
    StoryReport,
    evaluate_generator,
    playtest_calibration,
    read_playtest,
    render_table,
    spearman,
    summarize_stories,
    update_readme_table,
)
from dailycase.schema import MetaOut
from dailycase.solver import possible_culprits

ROOT = Path(__file__).resolve().parent.parent
SEEDS = [0, 1, 2]


# spearman ---------------------------------------------------------------------------------


def test_spearman_perfect_agreement_and_disagreement() -> None:
    assert spearman([1, 2, 3, 4], [10, 20, 30, 40]) == pytest.approx(1.0)
    assert spearman([1, 2, 3, 4], [40, 30, 20, 10]) == pytest.approx(-1.0)


def test_spearman_only_cares_about_order() -> None:
    assert spearman([1, 2, 3, 4], [1, 4, 9, 1000]) == pytest.approx(1.0)


def test_spearman_averages_tied_ranks() -> None:
    assert spearman([1, 2, 2, 3], [1, 2, 3, 4]) == pytest.approx(0.9487, abs=1e-3)


def test_spearman_is_undefined_for_tiny_or_constant_input() -> None:
    assert spearman([1], [1]) is None
    assert spearman([], []) is None
    assert spearman([5, 5, 5], [1, 2, 3]) is None
    assert spearman([1, 2, 3], [7, 7, 7]) is None


def test_spearman_rejects_mismatched_lengths() -> None:
    with pytest.raises(ValueError):
        spearman([1, 2], [1, 2, 3])


# read_playtest ----------------------------------------------------------------------------

HEADER = "tester,case_date,solve_seconds,accusations,fair\n"


def write_csv(tmp_path: Path, body: str, header: str = HEADER) -> Path:
    path = tmp_path / "results.csv"
    path.write_text(header + body, encoding="utf-8")
    return path


def test_header_only_and_empty_files_give_no_rows(tmp_path: Path) -> None:
    assert read_playtest(write_csv(tmp_path, "")) == []
    empty = tmp_path / "empty.csv"
    empty.write_text("", encoding="utf-8")
    assert read_playtest(empty) == []


def test_reads_rows_and_normalises_yes_no(tmp_path: Path) -> None:
    body = "ana,2026-12-09,252,2,YES\nbo,2026-12-10,310.5,3,no\n"
    rows = read_playtest(write_csv(tmp_path, body))
    assert rows[0] == PlaytestRow(
        tester="ana", case_date="2026-12-09", solve_seconds=252, accusations=2, fair=True
    )
    assert (rows[1].solve_seconds, rows[1].accusations, rows[1].fair) == (310.5, 3, False)


@pytest.mark.parametrize(
    ("body", "fragment"),
    [
        ("ana,2026-12-09,252,2,maybe\n", "line 2"),
        ("ana,2026-12-09,fast,2,yes\n", "line 2"),
        ("ana,2026-12-09,0,2,yes\n", "line 2"),
        ("ana,2026-12-09,100,4,yes\n", "line 2"),
        ("ana,2026-12-09,100,0,yes\n", "line 2"),
        ("ana,not-a-date,100,2,yes\n", "line 2"),
        ("ana,2026-12-09,100\n", "line 2"),
    ],
)
def test_bad_rows_are_rejected_with_a_line_number(tmp_path: Path, body: str, fragment: str) -> None:
    with pytest.raises(ValueError, match=fragment):
        read_playtest(write_csv(tmp_path, body))


def test_wrong_columns_are_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="columns"):
        read_playtest(write_csv(tmp_path, "a,b,c\n", header="name,date,time\n"))


# playtest_calibration ---------------------------------------------------------------------

SCORES = {"2026-12-09": 10, "2026-12-10": 15, "2026-12-11": 20}


def rows_for(times: dict[str, list[float]], fair: list[bool] | None = None) -> list[PlaytestRow]:
    rows = [
        PlaytestRow(tester=f"t{i}", case_date=d, solve_seconds=s, accusations=1, fair=True)
        for d, ts in times.items()
        for i, s in enumerate(ts)
    ]
    for row, flag in zip(rows, fair or [], strict=False):
        row.fair = flag
    return rows


GOOD_TIMES = {
    "2026-12-09": [100, 120, 140],
    "2026-12-10": [200, 220, 240],
    "2026-12-11": [300, 320, 340],
}


def test_calibration_uses_the_median_time_per_case() -> None:
    result = playtest_calibration(rows_for(GOOD_TIMES), SCORES)
    assert result.spearman == pytest.approx(1.0)
    assert (result.rows, result.cases, result.reason) == (9, 3, None)


def test_weak_calibration_is_reported_as_is() -> None:
    reversed_scores = {"2026-12-09": 20, "2026-12-10": 15, "2026-12-11": 10}
    result = playtest_calibration(rows_for(GOOD_TIMES), reversed_scores)
    assert result.spearman == pytest.approx(-1.0)


def test_fair_rate_counts_yes_answers() -> None:
    fair = [True] * 8 + [False]
    result = playtest_calibration(rows_for(GOOD_TIMES, fair), SCORES)
    assert result.fair_rate == pytest.approx(8 / 9)


def test_too_few_rows_or_cases_gives_no_number_and_says_why() -> None:
    seven = rows_for({"2026-12-09": [1, 2, 3], "2026-12-10": [4, 5], "2026-12-11": [6, 7]})
    few_rows = playtest_calibration(seven, SCORES)
    assert few_rows.spearman is None and "8" in (few_rows.reason or "")
    two_cases = rows_for({"2026-12-09": [1, 2, 3, 4, 5], "2026-12-10": [6, 7, 8, 9]})
    few_cases = playtest_calibration(two_cases, SCORES)
    assert few_cases.spearman is None and "3" in (few_cases.reason or "")
    assert playtest_calibration([], SCORES).spearman is None


def test_a_case_without_a_difficulty_score_is_an_error() -> None:
    with pytest.raises(ValueError, match="2026-12-11"):
        playtest_calibration(rows_for(GOOD_TIMES), {"2026-12-09": 10, "2026-12-10": 15})


# evaluate_generator -----------------------------------------------------------------------


def test_baseline_report_over_real_seeds() -> None:
    report = evaluate_generator(SEEDS)
    assert (report.seeds, report.generated, report.failures) == (3, 3, [])
    assert (report.unique_ok, report.minimal_ok) == (3, 3)
    assert report.cross_checked is False and report.cross_check_disagreements == 0
    assert sum(report.tier_counts.values()) == 3
    assert report.core_size_min <= report.core_size_mean <= report.core_size_max


def test_a_second_solver_that_agrees_is_counted_as_checked() -> None:
    report = evaluate_generator(SEEDS, cross_check=possible_culprits)
    assert report.cross_checked is True
    assert report.cross_check_disagreements == 0


def test_a_second_solver_that_disagrees_is_counted() -> None:
    report = evaluate_generator(SEEDS, cross_check=lambda entities, crime, clues: set())
    assert report.cross_check_disagreements == 3


def test_generation_failures_lower_the_yield_and_keep_the_message(monkeypatch) -> None:
    def flaky(seed: int):
        if seed == 1:
            raise GenerationError("seed 1: no valid case in 20 sub-seeds")
        return generate_formal(seed)

    monkeypatch.setattr(metrics, "generate_formal", flaky)
    report = evaluate_generator(SEEDS)
    assert (report.seeds, report.generated) == (3, 2)
    assert len(report.failures) == 1 and "seed 1" in report.failures[0]
    assert (report.unique_ok, report.minimal_ok) == (2, 2)


def test_a_core_that_does_not_entail_one_culprit_is_caught(monkeypatch) -> None:
    def broken(seed: int):
        formal = generate_formal(seed)
        if seed == 0:
            return formal.model_copy(update={"core": formal.core[:-1]})
        return formal

    monkeypatch.setattr(metrics, "generate_formal", broken)
    report = evaluate_generator(SEEDS)
    assert (report.generated, report.unique_ok, report.minimal_ok) == (3, 2, 2)


def test_a_redundant_clue_is_caught_as_non_minimal(monkeypatch) -> None:
    def padded(seed: int):
        formal = generate_formal(seed)
        if seed == 0:
            return formal.model_copy(update={"core": [*formal.core, *formal.herrings]})
        return formal

    monkeypatch.setattr(metrics, "generate_formal", padded)
    report = evaluate_generator(SEEDS)
    assert (report.unique_ok, report.minimal_ok) == (3, 2)


# summarize_stories and MeteredLLM ---------------------------------------------------------


def meta(source: str, attempts: int) -> MetaOut:
    return MetaOut(
        story_source=source,  # type: ignore[arg-type]
        story_attempts=attempts,
        model="m" if source == "llm" else None,
        generated_at="2026-12-09T00:00:00Z",
    )


def test_story_stats_split_first_try_retry_and_fallback() -> None:
    metas = [meta("llm", 1)] * 6 + [meta("llm", 2)] * 2 + [meta("template", 3)] * 2
    report = summarize_stories(metas, prompt_tokens=1000, completion_tokens=500)
    assert report == StoryReport(
        cases=10, first_try=6, llm_total=8, fallback=2, prompt_tokens=1000, completion_tokens=500
    )


def test_story_stats_for_no_cases_is_none() -> None:
    assert summarize_stories([], 0, 0) is None


class Counting:
    def __init__(self) -> None:
        self.fail = False

    def complete(self, system: str, user: str) -> LLMResult:
        if self.fail:
            raise LLMError("down")
        return LLMResult(
            text="x", model="m", provider="p", prompt_tokens=5, completion_tokens=2
        )


def test_metered_llm_totals_tokens_and_passes_results_through() -> None:
    inner = Counting()
    metered = MeteredLLM(inner)
    assert [metered.complete("s", "u").text for _ in range(3)] == ["x", "x", "x"]
    assert (metered.prompt_tokens, metered.completion_tokens, metered.calls) == (15, 6, 3)


def test_metered_llm_does_not_count_failed_calls() -> None:
    inner = Counting()
    metered = MeteredLLM(inner)
    metered.complete("s", "u")
    inner.fail = True
    with pytest.raises(LLMError):
        metered.complete("s", "u")
    assert (metered.prompt_tokens, metered.calls) == (5, 1)


def test_metered_llm_works_around_a_fake() -> None:
    metered = MeteredLLM(FakeLLM(["a"]))
    assert metered.complete("s", "u").text == "a"
    assert (metered.prompt_tokens, metered.completion_tokens) == (0, 0)


# render_table and update_readme_table -----------------------------------------------------


def table_rows(table: str) -> dict[str, str]:
    """label -> value for each body row of a two-column markdown table."""
    rows: dict[str, str] = {}
    for line in table.strip().splitlines()[2:]:  # skip the header and separator lines
        label, value = (cell.strip() for cell in line.strip().strip("|").split("|", 1))
        rows[label] = value
    return rows


FULL = Metrics(
    generator=GeneratorReport(
        seeds=100, generated=98, failures=["seed 5: x", "seed 9: y"], unique_ok=98, minimal_ok=98,
        cross_checked=True, cross_check_disagreements=0, core_size_min=5, core_size_mean=8.2,
        core_size_max=12, tier_counts={"easy": 10, "medium": 50, "hard": 38},
    ),
    stories=StoryReport(
        cases=50, first_try=30, llm_total=45, fallback=5, prompt_tokens=5000, completion_tokens=2500
    ),
    calibration=CalibrationReport(spearman=0.5, rows=9, cases=3, fair_rate=8 / 9, reason=None),
)  # fmt: skip


def test_empty_metrics_say_not_measured_everywhere() -> None:
    rows = table_rows(render_table(Metrics()))
    assert rows, "table has rows"
    for label, value in rows.items():
        assert NOT_MEASURED in value, f"{label}: {value}"


def test_measured_values_are_printed_exactly() -> None:
    rows = table_rows(render_table(FULL))
    assert "98/98 (100.0%)" in rows["Uniqueness"] and "100 seeds" in rows["Uniqueness"]
    assert "98/98 (100.0%)" in rows["Minimality"]
    assert "98/100 (98.0%)" in rows["Generation yield"]
    assert "agreed" in rows["Second solver"]
    assert "30/50 (60.0%)" in rows["Story fidelity (first try)"]
    assert "5/50 (10.0%)" in rows["Template fallback rate"]
    for fragment in ("easy 10", "medium 50", "hard 38"):
        assert fragment in rows["Difficulty tiers"]
    calibration = rows["Difficulty calibration"]
    assert "0.50" in calibration and "9 playtest rows" in calibration
    assert "150" in rows["Tokens per case"]


def test_second_solver_row_distinguishes_not_run_from_disagreement() -> None:
    gen = FULL.generator
    not_run = Metrics(generator=gen.model_copy(update={"cross_checked": False}))
    assert "not run" in table_rows(render_table(not_run))["Second solver"]
    bad = Metrics(generator=gen.model_copy(update={"cross_check_disagreements": 2}))
    assert "2 disagreement" in table_rows(render_table(bad))["Second solver"]


def test_unmeasured_sections_stay_unmeasured_next_to_measured_ones() -> None:
    rows = table_rows(render_table(Metrics(generator=FULL.generator)))
    assert NOT_MEASURED in rows["Story fidelity (first try)"]
    assert NOT_MEASURED in rows["Tokens per case"]
    assert NOT_MEASURED in rows["Difficulty calibration"]


def test_calibration_that_could_not_be_computed_explains_why() -> None:
    cal = CalibrationReport(
        spearman=None, rows=3, cases=1, fair_rate=None, reason="needs at least 8 rows"
    )
    value = table_rows(render_table(Metrics(calibration=cal)))["Difficulty calibration"]
    assert NOT_MEASURED in value and "at least 8 rows" in value


def test_metrics_json_round_trip() -> None:
    assert Metrics.model_validate_json(FULL.model_dump_json()) == FULL


SAMPLE = f"intro\n{README_START}\nold table\nmore old\n{README_END}\noutro\n"


def test_update_replaces_only_what_is_between_the_markers() -> None:
    expected = f"intro\n{README_START}\nNEW\n{README_END}\noutro\n"
    assert update_readme_table(SAMPLE, "NEW") == expected


def test_update_is_idempotent() -> None:
    once = update_readme_table(SAMPLE, "| a | b |")
    assert update_readme_table(once, "| a | b |") == once


@pytest.mark.parametrize(
    "text", ["no markers at all", f"{README_START} only start", f"{README_END} then {README_START}"]
)
def test_update_needs_both_markers_in_order(text: str) -> None:
    with pytest.raises(ValueError, match="metrics"):
        update_readme_table(text, "x")


def test_the_real_readme_keeps_its_markers() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert README_START in readme and README_END in readme
    updated = update_readme_table(readme, render_table(Metrics()))
    assert NOT_MEASURED in updated
