# Daily Case

A daily murder-mystery puzzle where a constraint solver guarantees every case has exactly one
answer. An LLM (from M3) only writes prose around facts the code has already verified.

Status: **Milestones 1-2 done (core engine and generator, template stories only); no LLM story
layer yet.** The player UI in `site/` exists with one hand-verified sample case. See `SPEC.md`
for the full design.

## The problem

Puzzle generators that let an LLM invent clues often ship cases with no answer or several. Here
the hidden world, the clues, and the culprit come from code. A CP-SAT solver checks that the
clues entail exactly one culprit, and a second solver (Z3, tests only) cross-checks it.

## Pipeline (target design, SPEC section 4)

```
seed -> hidden world -> true clues -> sufficient set (solver) -> minimize
     -> red herrings -> difficulty + eliminations -> story -> verify -> cases/<date>.json
```

Built so far: hidden world, the 8 clue types, the solver, minimization, red herrings, a
provisional difficulty score, elimination explanations, and an offline template story. Not built
yet: the LLM story layer and round-trip verification (M3).

## Develop

```
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"      # Windows (cmd)
.venv\Scripts\python -m pytest -m "not slow"         # fast suite, offline
.venv\Scripts\python -m ruff check .
.venv\Scripts\python -m pytest -m slow               # 1,000-seed entailment sweeps
.venv\Scripts\python -m dailycase.generate --days 30 # fill missing case files in site\cases
```

`make install`, `make test`, `make test-slow`, and `make gen DAYS=30` do the same where `make` is
available. On Windows, if pytest fails with `PermissionError` on its Temp folder, add
`--basetemp=.pytest_tmp`.

## Measured results

| Metric | Result |
|---|---|
| Entailment + minimality, 1,000 seeds (AC2, AC3) | not measured yet |
| Generation yield, story fidelity, template fallback, difficulty calibration | not measured yet |

Metrics here come only from `make eval` (M5). The fast suite checks CP-SAT versus Z3 agreement on
10 seeds of real generator output; the 1,000-seed sweep over the generator is marked `slow`.

## What failed or surprised me

- My first idea for speeding up the solver was wrong. I planned to reuse the carrier from each
  feasible solution, but the suspect was forced to be that carrier, so it told me nothing new.
  What worked: solve unconstrained, ban the carrier found, and re-solve until infeasible.
- The solver speed-up combined two changes (one CP-SAT worker, and the ban-and-resolve loop). The
  suite went from roughly 173 s to 79 s, but I did not time them separately.
- OR-Tools 9.15 has no `.Not()` on literals; the method is `.negated()`. I checked the installed
  package instead of relying on memory.
- `make` is not installed on the Windows development machine, so local runs use pytest directly.
- The hand-made sample case in `site/cases/` stores clue `args` as 0-based integers, while SPEC
  section 6 shows string ids. Generated cases use string ids as the spec says. The UI does not
  read `args`, so the sample still plays; it gets replaced by generated cases in M4.
