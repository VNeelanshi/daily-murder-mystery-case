# Daily Case

A daily murder-mystery puzzle where a constraint solver guarantees every case has exactly one
answer. An LLM (from M3) only writes prose around facts the code has already verified.

Status: **Milestone 1 (core engine) done; no generator or story layer yet.** The player UI in
`site/` exists with one hand-verified sample case. See `SPEC.md` for the full design.

## The problem

Puzzle generators that let an LLM invent clues often ship cases with no answer or several. Here
the hidden world, the clues, and the culprit come from code. A CP-SAT solver checks that the
clues entail exactly one culprit, and a second solver (Z3, tests only) cross-checks it.

## Pipeline (target design, SPEC section 4)

```
seed -> hidden world -> true clues -> sufficient set (solver) -> minimize
     -> red herrings -> difficulty + eliminations -> story -> verify -> cases/<date>.json
```

Built so far: hidden world, the 8 clue types, and the solver. The rest is not built yet.

## Develop

```
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"      # Windows (cmd)
.venv\Scripts\python -m pytest -m "not slow"         # fast suite, offline
.venv\Scripts\python -m ruff check .
.venv\Scripts\python -m pytest -m slow               # 1,000-seed entailment sweep
```

`make install`, `make test`, and `make test-slow` do the same where `make` is available.

## Measured results

| Metric | Result |
|---|---|
| Fast suite | 385 tests passed before the seed counts were trimmed; not re-measured since |
| Entailment + minimality, 1,000 seeds (AC2, AC3) | not measured yet |
| Generation yield, story fidelity, template fallback, difficulty calibration | not measured yet |

The fast suite includes CP-SAT versus Z3 agreement on a small sample of seeds. That sample uses a
test-only clue-set builder; AC2 and AC3 are re-checked against the real generator in M2.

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
