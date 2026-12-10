"""Compute the difficulty-calibration number from playtest/results.csv.

    python scripts/playtest.py [--results playtest/results.csv] [--cases-dir site/cases]
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from pathlib import Path

from dailycase.metrics import (
    NOT_MEASURED,
    CalibrationReport,
    PlaytestRow,
    playtest_calibration,
    read_playtest,
)

ROOT = Path(__file__).resolve().parents[1]


def load_scores(rows: Sequence[PlaytestRow], cases_dir: Path) -> dict[str, int]:
    """case date -> difficulty score, read from each case file the playtest mentions."""
    scores: dict[str, int] = {}
    for day in sorted({row.case_date for row in rows}):
        path = cases_dir / f"{day}.json"
        if not path.is_file():
            raise ValueError(f"playtest mentions case {day} but {path} does not exist")
        scores[day] = int(json.loads(path.read_text(encoding="utf-8"))["difficulty"]["score"])
    return scores


def calibration_from_files(results: Path, cases_dir: Path) -> CalibrationReport:
    rows = read_playtest(results) if results.is_file() else []
    return playtest_calibration(rows, load_scores(rows, cases_dir))


def describe(report: CalibrationReport) -> str:
    if report.spearman is None:
        return f"Difficulty calibration: {NOT_MEASURED} ({report.reason})"
    text = (
        f"Difficulty calibration (Spearman, score vs median solve time): {report.spearman:.2f} "
        f"from {report.rows} playtest rows over {report.cases} cases"
    )
    if report.fair_rate is not None:
        text += f"; {100 * report.fair_rate:.0f}% rated the case fair"
    return text


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Difficulty calibration from playtest results.")
    parser.add_argument("--results", type=Path, default=ROOT / "playtest" / "results.csv")
    parser.add_argument("--cases-dir", type=Path, default=ROOT / "site" / "cases")
    args = parser.parse_args(argv)
    print(describe(calibration_from_files(args.results, args.cases_dir)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
