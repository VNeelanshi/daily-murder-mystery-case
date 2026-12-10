# Daily Case

A daily murder-mystery puzzle where a constraint solver guarantees every case has exactly one
answer. An LLM (from M3) only writes prose around facts the code has already verified.

Status: **Built and tested offline; not yet launched.** The generator, the opt-in LLM story layer
(with a template fallback), the player UI with a daily "case unsealed" intro and an earlier-cases
list, the eval and playtest scripts, and three GitHub workflows are written. Not done yet: the
LLM path has only run against a scripted fake model, never a real one; the workflows have not run
on GitHub; and the difficulty calibration needs a human playtest. See `SPEC.md` for the design.

## The problem

Puzzle generators that let an LLM invent clues often ship cases with no answer or several. Here
the hidden world, the clues, and the culprit come from code. A CP-SAT solver checks that the
clues entail exactly one culprit, and a second solver (Z3, tests only) cross-checks it.

## Pipeline

```
 seed
  |
  v
[1] hidden world        code: who was where, who carried what
  |
  v
[2] true clues          code: every clue that holds in that world
  |
  v
[3] sufficient set      CP-SAT: the clues must leave exactly one possible culprit
  |
  v
[4] minimize            delete clues one by one while the culprit stays forced (core <= 12)
  |
  v
[5] red herrings        1-3 extra true clues that are not needed
  |
  v
[6] difficulty +        provisional score; per-suspect "why not them" clue sets
    eliminations
  |
  v
[7] story               LLM writes prose around the verified clues, or a template does
  |     ^
  |     +-- round-trip check: a second call must read each testimony back as exactly
  |         its original clue; 3 failed attempts fall back to the template
  v
[8] site/cases/<date>.json (+ .solution.json)
```

Steps 1 to 6 are code and the solver only. The LLM can change only the clue wording, title, intro
and the closing reveal line in step 7; every other field is fixed before it runs, and a reply that
disturbs a clue is rejected.

## Develop

```
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"      # Windows (cmd)
.venv\Scripts\python -m pytest -m "not slow"         # fast suite, offline
.venv\Scripts\python -m ruff check .
.venv\Scripts\python -m pytest -m slow               # 1,000-seed entailment sweeps
.venv\Scripts\python -m dailycase.generate --days 30 # fill missing case files in site\cases
.venv\Scripts\python scripts\eval.py --no-llm        # measure 100 seeds, refresh the table below
.venv\Scripts\python scripts\playtest.py             # difficulty calibration from playtest\results.csv
```

To play locally, serve the `site` folder (opening `index.html` from disk only shows the demo
case, because browsers block `fetch` on `file://`):

```
.venv\Scripts\python -m http.server 8000 --directory site
```

Then open http://localhost:8000/. `?case=YYYY-MM-DD` opens a specific earlier case.

LLM stories are off by default. To use them, put model ids in `data/llm.json` (check each
provider's current docs), set the key variables listed in `.env.example`, and add `--llm`:

```
.venv\Scripts\python -m dailycase.generate --days 30 --llm
```

`make install`, `make test`, `make test-slow`, `make gen DAYS=30`, `make serve` and `make eval` do
the same where `make` is available. On Windows, if pytest fails with `PermissionError` on its Temp folder, add
`--basetemp=.pytest_tmp`.

## Measured results

<!-- metrics:start -->
| Metric | Result |
|---|---|
| Uniqueness | 100/100 (100.0%) over 100 seeds |
| Minimality | 100/100 (100.0%) |
| Generation yield | 100/100 (100.0%) |
| Second solver | Z3 agreed with CP-SAT on every checked case |
| Story fidelity (first try) | not measured yet |
| Template fallback rate | not measured yet |
| Difficulty tiers | easy 14, medium 65, hard 21 (core clues 3-12, mean 8.0) |
| Difficulty calibration | not measured yet (needs at least 8 playtest rows, have 0) |
| Tokens per case | not measured yet |
<!-- metrics:end -->

This table is written by `make eval` and nothing else. `make eval` checks 100 seeds by default
(`--seeds N` changes it), which is fewer than the 1,000 the SPEC first asked for, and the table
reports the number actually checked. The full 1,000-seed sweep still exists as a `slow` test.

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
- The hand-made sample case in `site/cases/` (case No. 1) stores clue `args` as 0-based integers,
  while SPEC section 6 shows string ids. Generated cases use string ids as the spec says. The UI
  does not read `args`, so both kinds play. I kept the sample because `tests/ui_smoke.js` asserts
  against it.
- I guessed the provisional difficulty thresholds (14 and 20) and predicted most cases would land
  in "hard". The first measurement showed otherwise (easy 14, medium 65, hard 21 over 100 seeds),
  so the cutoffs are not badly placed. They are still uncalibrated: the score has not been
  compared with real solve times yet.
- Some cores reach the 12-clue cap, so the cap is doing real work. Yield was still 100% over 100
  seeds, but I did not look at how many sub-seed retries that took.
- The streak code assumed cases are played in order, so letting players open earlier cases would
  have reset their streak. Earlier cases now count toward played and won but never move the streak
  (tested in `tests/ui_ceremony.js`).
- Commits pushed by a workflow with the default token do not trigger other workflows, so the
  weekly generate job starts the Pages deploy itself. Untested until it runs on GitHub.
