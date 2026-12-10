"""Produce metrics.json and refresh the README results table.

    python scripts/eval.py [--seeds 100] [--stories 50] [--no-llm] [--no-z3]

Only numbers measured by this run are written; anything not measured says so.
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Sequence
from datetime import timedelta
from pathlib import Path

from dailycase.generate import LAUNCH_DATE, build_case, seed_for_date
from dailycase.llm import (
    DEFAULT_CONFIG_PATH,
    LLMClient,
    LLMError,
    MeteredLLM,
    build_client,
    load_config,
)
from dailycase.metrics import (
    CrossCheck,
    Metrics,
    StoryReport,
    evaluate_generator,
    render_table,
    summarize_stories,
    update_readme_table,
)
from dailycase.settings import load_settings
from playtest import calibration_from_files

ROOT = Path(__file__).resolve().parents[1]


def load_second_solver() -> CrossCheck | None:
    """Z3 lives in tests/ because it is a dev-only dependency. None if it is not installed."""
    sys.path.insert(0, str(ROOT / "tests"))
    try:
        from z3_check import z3_possible_culprits
    except ImportError:
        return None
    return z3_possible_culprits


def story_report(
    count: int, llm_override: LLMClient | None, config_path: Path
) -> StoryReport | None:
    if count <= 0:
        return None
    try:
        llm = llm_override or build_client(load_config(config_path), os.environ)
    except (LLMError, OSError, ValueError) as exc:
        print(f"story metrics skipped: {exc}")
        return None
    metered = MeteredLLM(llm)
    settings = load_settings()
    metas = []
    for i in range(count):
        day = LAUNCH_DATE + timedelta(days=i + 1)
        case, _ = build_case(seed_for_date(day), day, settings, metered)
        metas.append(case.meta)
    return summarize_stories(metas, metered.prompt_tokens, metered.completion_tokens)


def main(argv: Sequence[str] | None = None, *, llm_override: LLMClient | None = None) -> int:
    parser = argparse.ArgumentParser(description="Measure the generator and refresh the README.")
    parser.add_argument("--seeds", type=int, default=100, help="generator seeds to check")
    parser.add_argument("--stories", type=int, default=50, help="LLM stories to measure")
    parser.add_argument("--no-llm", action="store_true", help="skip the story metrics")
    parser.add_argument("--no-z3", action="store_true", help="skip the second-solver cross-check")
    parser.add_argument("--llm-config", type=Path, default=DEFAULT_CONFIG_PATH)
    parser.add_argument("--playtest", type=Path, default=ROOT / "playtest" / "results.csv")
    parser.add_argument("--cases-dir", type=Path, default=ROOT / "site" / "cases")
    parser.add_argument("--metrics", type=Path, default=ROOT / "metrics.json")
    parser.add_argument("--readme", type=Path, default=ROOT / "README.md")
    args = parser.parse_args(argv)
    if args.seeds < 1:
        parser.error("--seeds must be at least 1")

    readme = args.readme.read_text(encoding="utf-8")
    update_readme_table(readme, "")  # fail now if the markers are missing, not after the long run

    second_solver = None if args.no_z3 else load_second_solver()
    if second_solver is None:
        print("second solver (Z3) not used")
    print(f"checking {args.seeds} seeds...")
    generator = evaluate_generator(list(range(args.seeds)), second_solver)
    stories = None if args.no_llm else story_report(args.stories, llm_override, args.llm_config)
    calibration = calibration_from_files(args.playtest, args.cases_dir)

    metrics = Metrics(generator=generator, stories=stories, calibration=calibration)
    args.metrics.write_bytes((metrics.model_dump_json(indent=2) + "\n").encode("utf-8"))
    updated = update_readme_table(readme, render_table(metrics))
    args.readme.write_bytes(updated.encode("utf-8"))
    print(render_table(metrics))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
