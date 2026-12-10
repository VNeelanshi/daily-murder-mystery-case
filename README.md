# Daily Case

A daily murder-mystery puzzle where a constraint solver guarantees every case has exactly one
answer. An LLM (from M3) only writes prose around facts the code has already verified.

Status: **Milestones 1-3 done (core engine, generator, and an opt-in LLM story layer with a
template fallback).** The LLM path has only been tested against a scripted fake model, never a
real one. The player UI in `site/` exists with one hand-verified sample case. See `SPEC.md` for
the full design.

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
provisional difficulty score, elimination explanations, an offline template story, and the story
layer: a failover LLM client, structural checks, and a round-trip check that accepts a story only
if a second model call extracts exactly the original clues. After 3 failed attempts the case
ships with the template story. The LLM can change only the clue text, title, intro and reveal
line; code owns every other field.

## Develop

```
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"      # Windows (cmd)
.venv\Scripts\python -m pytest -m "not slow"         # fast suite, offline
.venv\Scripts\python -m ruff check .
.venv\Scripts\python -m pytest -m slow               # 1,000-seed entailment sweeps
.venv\Scripts\python -m dailycase.generate --days 30 # fill missing case files in site\cases
```

LLM stories are off by default. To use them, put model ids in `data/llm.json` (check each
provider's current docs), set the key variables listed in `.env.example`, and add `--llm`:

```
.venv\Scripts\python -m dailycase.generate --days 30 --llm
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
- The tests caught two of my own mistakes in M3: `publish_days` accepted an `llm` argument but
  never passed it on, and one test I wrote gave a provider a key, so it could never fail the way
  it claimed to.
- The writer cannot name the culprit in the reveal line, because it is never told who it is. It
  writes a `{culprit}` placeholder and code fills in the name.
- The hand-made sample case in `site/cases/` stores clue `args` as 0-based integers, while SPEC
  section 6 shows string ids. Generated cases use string ids as the spec says. The UI does not
  read `args`, so the sample still plays; it gets replaced by generated cases in M4.
