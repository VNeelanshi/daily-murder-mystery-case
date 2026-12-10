from __future__ import annotations

import csv
import io
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from datetime import date
from math import sqrt
from pathlib import Path
from statistics import median

from pydantic import BaseModel

from .clues import Clue
from .difficulty import difficulty_for
from .generate import GenerationError, generate_formal
from .schema import Crime, Entities, MetaOut
from .solver import possible_culprits

README_START = "<!-- metrics:start -->"
README_END = "<!-- metrics:end -->"
NOT_MEASURED = "not measured yet"
MIN_PLAYTEST_ROWS = 8
MIN_PLAYTEST_CASES = 3
PLAYTEST_COLUMNS = ["tester", "case_date", "solve_seconds", "accusations", "fair"]
TIERS = ("easy", "medium", "hard")

CrossCheck = Callable[[Entities, Crime, Sequence[Clue]], set[str]]


class GeneratorReport(BaseModel):
    seeds: int
    generated: int
    failures: list[str]
    unique_ok: int
    minimal_ok: int
    cross_checked: bool
    cross_check_disagreements: int
    core_size_min: int | None
    core_size_mean: float | None
    core_size_max: int | None
    tier_counts: dict[str, int]


class StoryReport(BaseModel):
    cases: int
    first_try: int
    llm_total: int
    fallback: int
    prompt_tokens: int
    completion_tokens: int


class PlaytestRow(BaseModel):
    tester: str
    case_date: str
    solve_seconds: float
    accusations: int
    fair: bool


class CalibrationReport(BaseModel):
    spearman: float | None
    rows: int
    cases: int
    fair_rate: float | None
    reason: str | None


class Metrics(BaseModel):
    generator: GeneratorReport | None = None
    stories: StoryReport | None = None
    calibration: CalibrationReport | None = None


# --- statistics ------------------------------------------------------------------------------


def _ranks(values: Sequence[float]) -> list[float]:
    """1-based ranks; tied values share the average of the ranks they span."""
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return ranks


def spearman(xs: Sequence[float], ys: Sequence[float]) -> float | None:
    """Rank correlation with average ranks for ties. None when it is undefined."""
    if len(xs) != len(ys):
        raise ValueError(f"spearman needs equal lengths, got {len(xs)} and {len(ys)}")
    n = len(xs)
    if n < 2:
        return None
    rx, ry = _ranks(xs), _ranks(ys)
    mean = (n + 1) / 2
    cov = sum((a - mean) * (b - mean) for a, b in zip(rx, ry, strict=True))
    var_x = sum((a - mean) ** 2 for a in rx)
    var_y = sum((b - mean) ** 2 for b in ry)
    if var_x == 0 or var_y == 0:
        return None
    return cov / sqrt(var_x * var_y)


# --- playtest ---------------------------------------------------------------------------------


def read_playtest(path: Path) -> list[PlaytestRow]:
    """Columns: tester,case_date,solve_seconds,accusations,fair (yes/no). Raises ValueError with
    the line number on a bad row; an empty or header-only file gives []."""
    text = path.read_text(encoding="utf-8")
    if not text.strip():
        return []
    reader = csv.reader(io.StringIO(text))
    header = [cell.strip() for cell in next(reader)]
    if header != PLAYTEST_COLUMNS:
        raise ValueError(f"{path}: expected columns {PLAYTEST_COLUMNS}, got {header}")
    rows: list[PlaytestRow] = []
    for raw in reader:
        if not any(cell.strip() for cell in raw):
            continue
        where = f"{path} line {reader.line_num}"
        if len(raw) != len(PLAYTEST_COLUMNS):
            raise ValueError(f"{where}: expected {len(PLAYTEST_COLUMNS)} columns, got {len(raw)}")
        tester, case_date, seconds, accusations, fair = (cell.strip() for cell in raw)
        try:
            date.fromisoformat(case_date)
            solve_seconds = float(seconds)
            count = int(accusations)
        except ValueError as exc:
            raise ValueError(f"{where}: {exc}") from exc
        if solve_seconds <= 0:
            raise ValueError(f"{where}: solve_seconds must be positive, got {seconds}")
        if not 1 <= count <= 3:
            raise ValueError(f"{where}: accusations must be 1 to 3, got {accusations}")
        if fair.lower() not in ("yes", "no"):
            raise ValueError(f"{where}: fair must be yes or no, got {fair!r}")
        rows.append(
            PlaytestRow(
                tester=tester,
                case_date=case_date,
                solve_seconds=solve_seconds,
                accusations=count,
                fair=fair.lower() == "yes",
            )
        )
    return rows


def playtest_calibration(
    rows: Sequence[PlaytestRow], scores: Mapping[str, int]
) -> CalibrationReport:
    """Spearman between each case's difficulty score and its median human solve time."""
    by_case: dict[str, list[float]] = {}
    for row in rows:
        if row.case_date not in scores:
            raise ValueError(f"no difficulty score for case {row.case_date}")
        by_case.setdefault(row.case_date, []).append(row.solve_seconds)

    fair_rate = sum(r.fair for r in rows) / len(rows) if rows else None
    reason: str | None = None
    rho: float | None = None
    if len(rows) < MIN_PLAYTEST_ROWS:
        reason = f"needs at least {MIN_PLAYTEST_ROWS} playtest rows, have {len(rows)}"
    elif len(by_case) < MIN_PLAYTEST_CASES:
        reason = f"needs at least {MIN_PLAYTEST_CASES} different cases, have {len(by_case)}"
    else:
        dates = sorted(by_case)
        rho = spearman([scores[d] for d in dates], [median(by_case[d]) for d in dates])
        if rho is None:
            reason = "all difficulty scores or all median times are identical"
    return CalibrationReport(
        spearman=rho, rows=len(rows), cases=len(by_case), fair_rate=fair_rate, reason=reason
    )


# --- generator and story evaluation -----------------------------------------------------------


def evaluate_generator(
    seeds: Sequence[int], cross_check: CrossCheck | None = None
) -> GeneratorReport:
    failures: list[str] = []
    unique_ok = minimal_ok = disagreements = 0
    sizes: list[int] = []
    tiers: Counter[str] = Counter()

    for seed in seeds:
        try:
            formal = generate_formal(seed)
        except GenerationError as exc:
            failures.append(str(exc))
            continue
        sc, core = formal.scenario, formal.core
        entities, crime = sc.entities, sc.crime

        found = possible_culprits(entities, crime, core)
        drops = [core[:i] + core[i + 1 :] for i in range(len(core))]
        drop_found = [possible_culprits(entities, crime, d) for d in drops]
        is_unique = found == {sc.culprit}
        unique_ok += is_unique
        minimal_ok += is_unique and all(len(s) >= 2 for s in drop_found)

        if cross_check is not None:
            agree = cross_check(entities, crime, core) == found and all(
                cross_check(entities, crime, d) == s for d, s in zip(drops, drop_found, strict=True)
            )
            disagreements += not agree

        sizes.append(len(core))
        tiers[difficulty_for(core).tier] += 1

    return GeneratorReport(
        seeds=len(seeds),
        generated=len(sizes),
        failures=failures,
        unique_ok=unique_ok,
        minimal_ok=minimal_ok,
        cross_checked=cross_check is not None,
        cross_check_disagreements=disagreements,
        core_size_min=min(sizes) if sizes else None,
        core_size_mean=sum(sizes) / len(sizes) if sizes else None,
        core_size_max=max(sizes) if sizes else None,
        tier_counts=dict(tiers),
    )


def summarize_stories(
    metas: Sequence[MetaOut], prompt_tokens: int, completion_tokens: int
) -> StoryReport | None:
    """Stats for cases that were written with an LLM available (template-only cases do not
    belong here). None when there are no cases."""
    if not metas:
        return None
    return StoryReport(
        cases=len(metas),
        first_try=sum(m.story_source == "llm" and m.story_attempts == 1 for m in metas),
        llm_total=sum(m.story_source == "llm" for m in metas),
        fallback=sum(m.story_source == "template" for m in metas),
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
    )


# --- rendering --------------------------------------------------------------------------------


def _fraction(n: int, d: int) -> str:
    return f"{n}/{d} ({100 * n / d:.1f}%)" if d else f"{n}/{d}"


def render_table(metrics: Metrics) -> str:
    gen, stories, cal = metrics.generator, metrics.stories, metrics.calibration

    if gen is None:
        uniqueness = minimality = yield_ = solver = tiers = NOT_MEASURED
    else:
        uniqueness = f"{_fraction(gen.unique_ok, gen.generated)} over {gen.seeds} seeds"
        minimality = _fraction(gen.minimal_ok, gen.generated)
        yield_ = _fraction(gen.generated, gen.seeds)
        n = gen.cross_check_disagreements
        if not gen.cross_checked:
            solver = "not run (CP-SAT only)"
        elif n:
            solver = f"{n} disagreement{'s' if n != 1 else ''} with CP-SAT"
        else:
            solver = "Z3 agreed with CP-SAT on every checked case"
        tiers = ", ".join(f"{t} {gen.tier_counts.get(t, 0)}" for t in TIERS)
        if gen.core_size_min is not None:
            tiers += (
                f" (core clues {gen.core_size_min}-{gen.core_size_max}, "
                f"mean {gen.core_size_mean:.1f})"
            )

    if stories is None:
        fidelity = fallback = tokens = NOT_MEASURED
    else:
        fidelity = _fraction(stories.first_try, stories.cases)
        fallback = _fraction(stories.fallback, stories.cases)
        total = stories.prompt_tokens + stories.completion_tokens
        tokens = f"{total / stories.cases:.0f} (billed cost not verified)"

    if cal is None:
        calibration = NOT_MEASURED
    elif cal.spearman is None:
        calibration = f"{NOT_MEASURED} ({cal.reason})"
    else:
        calibration = f"{cal.spearman:.2f} ({cal.rows} playtest rows, {cal.cases} cases)"
        if cal.fair_rate is not None:
            calibration += f"; {100 * cal.fair_rate:.0f}% rated the case fair"

    rows = {
        "Uniqueness": uniqueness,
        "Minimality": minimality,
        "Generation yield": yield_,
        "Second solver": solver,
        "Story fidelity (first try)": fidelity,
        "Template fallback rate": fallback,
        "Difficulty tiers": tiers,
        "Difficulty calibration": calibration,
        "Tokens per case": tokens,
    }
    lines = ["| Metric | Result |", "|---|---|"]
    lines += [f"| {label} | {value} |" for label, value in rows.items()]
    return "\n".join(lines)


def update_readme_table(readme: str, table: str) -> str:
    """Replace what sits between the metrics markers; everything else is left alone."""
    start, end = readme.find(README_START), readme.find(README_END)
    if start == -1 or end == -1 or end < start:
        raise ValueError(f"README needs {README_START} followed by {README_END}")
    return readme[: start + len(README_START)] + "\n" + table.strip("\n") + "\n" + readme[end:]
