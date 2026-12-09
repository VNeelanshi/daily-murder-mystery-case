# CLAUDE.md: Daily Case

Read `SPEC.md` first. It is the source of truth. If this file and the spec disagree, stop and ask.

## What this project is
A daily murder-mystery puzzle where a constraint solver guarantees every case has exactly one answer. The LLM only writes prose around verified facts.

## Non-negotiable rules
1. **The LLM never decides facts.** It does not choose the culprit, the clues, the difficulty, or fairness. Code and the solver do. If a change would let LLM output alter a formal clue, refuse and flag it.
2. **Tests first.** For each milestone, write the failing tests from the spec's acceptance criteria *before* the implementation. Show me the failing run, then implement.
3. **Deterministic by seed.** Same seed + settings => identical formal case. No unseeded randomness, no wall-clock dependence in generation logic.
4. **The suite runs offline.** `make test` must pass with no API keys and no network. Use `FakeLLM` for anything that touches a model.
5. **No secrets in the repo.** Keys come from env vars. Keep `.env.example` current. Never commit `.env`.
6. **Synthetic content only.** No real people, brands, or places in names, settings, or stories.
7. **Never fabricate numbers.** Metrics in the README come only from `make eval` output. If a number isn't measured yet, say "not measured yet."
8. **`docs/MY_EXPLANATION.md` is mine.** Create an empty stub with the prompts from AC11 if missing, but never write its content.
9. **The UI in `site/` is finished.** Do not redesign it. Change it only to fix a bug or when the case schema changes, keep it framework-free, and run `node tests/ui_smoke.js` after any change. Generated cases must match SPEC section 6 exactly.

## How we work
- **Plan before code.** At the start of each milestone, propose a short plan (files, functions, test list) and wait for my OK.
- **Small steps, small commits.** One logical change per commit, with a clear message.
- **Ask, don't guess,** when the spec is ambiguous. One question at a time.
- **Don't expand scope.** Everything in SPEC section 1's non-goals stays out. If you think something should be added, say so and let me decide.
- **No new dependencies without asking.** Allowed up front: `pydantic` (v2), `ortools`, `pytest`, `ruff`, `httpx`. Test-only: `z3-solver`. Check current versions and APIs when installing; don't assume them from memory.
- **No frontend frameworks or build tools.** Vanilla HTML/JS/CSS in `site/`.
- **Free models change often.** Don't hardcode model ids. Read them from config and tell me to verify them against provider docs.

## Stack
- Python 3.11+
- Pydantic v2 for all schemas (the case file, clue types, story output)
- OR-Tools CP-SAT for the solver
- pytest, ruff
- GitHub Actions for CI and scheduled generation
- GitHub Pages for hosting

## Layout
```
src/dailycase/   schema, world, clues, solver, difficulty, generate, story, verify, llm
data/settings/   themed setting JSON files
site/            static player UI (already built; see rule 9)
site/cases/      generated case files (committed), read by the UI
tests/           pytest suite
scripts/         eval and playtest tools
docs/            MY_EXPLANATION.md (human-written), design notes
playtest/        results.csv
```

## Commands (keep these working; add to the Makefile as milestones land)
- `make install`: set up the environment
- `make test`: lint plus the fast test suite, offline (excludes tests marked `slow`)
- `make test-slow`: the `slow` tests only, such as the 1,000-seed entailment sweep (run in CI and `make eval`)
- `make gen DAYS=30`: generate missing case files for the next N days
- `make serve`: serve `site/` locally
- `make eval`: produce `metrics.json` and update the README metrics table

## Code conventions
- Type hints everywhere; Pydantic models at every boundary.
- Pure functions for world, clue, and solver logic. Keep I/O at the edges.
- Each clue type implements the same interface (evaluate, to_constraints, normalize, render). Adding a type must not touch solver core.
- Error messages should say what failed and which seed or case id.
- Comments explain *why*, not what.

## Definition of done (for any milestone)
- [ ] Tests for the milestone pass, offline
- [ ] `ruff` clean
- [ ] Works from a clean clone with the documented commands
- [ ] README updated with real, measured results only
- [ ] A note added to the README's "What failed or surprised me" section if anything did
- [ ] I've been told what's left and what was deliberately cut

## Before you say "done"
Run `make test` and show the output. Then list: what you built, what you didn't, and anything you're unsure about.
