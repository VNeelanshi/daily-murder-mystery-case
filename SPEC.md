# Daily Case: SPEC

A new murder mystery every day, Wordle-style. Every case is **provably solvable with exactly one answer**, because a constraint solver, not the LLM, decides the facts. The LLM only dresses verified facts in a story, and a second pass checks it didn't change them.

Free to run, free to play, mobile-first, no backend.

> **The one rule that makes this project worth building:** the LLM never decides who the culprit is, which clues exist, or whether a puzzle is fair. Code and a solver do that. The LLM writes prose around facts it has been handed.

---

## 1. Goals and non-goals

### Goals (v1)
1. A generator that produces fair, uniquely solvable cases from an integer seed.
2. A story layer (LLM + deterministic template fallback) with a round-trip fidelity check.
3. A static mobile web page where a player solves today's case in about 5 minutes.
4. A scheduled job that pre-generates the next 30 days of cases, so play time needs no LLM calls.
5. Published, reproducible numbers about quality (see section 9).

### Non-goals (v1): do not build these
- Liars or unreliable witnesses (candidate for v2)
- Room adjacency / movement rules (v2)
- Accounts, backend, database, leaderboards
- Archive browser UI, images, audio, animations
- Multiple crimes per case

---

## 2. The puzzle model

### Entities (per case)
- **6 suspects** (synthetic names, never real people)
- **6 rooms** (from a themed setting)
- **3 time slots** (e.g. 8pm, 9pm, 10pm)
- **6 items** (one per suspect)
- **1 crime** = `(crime_room, crime_time, crime_item)`, stated publicly up front

### Hidden world (the truth, generated from the seed)
- `location[suspect][time] -> room` (rooms can hold several suspects)
- `carries[suspect] -> item` (a bijection: every suspect carries exactly one distinct item)

### Public rules (shown to the player; they are also the solver's base constraints)
- **R1.** Every suspect carried exactly one item, and no two suspects carried the same item.
- **R2.** Every suspect was in exactly one room at each time.
- **R3.** Whoever carried the crime item was in the crime room at the crime time.
- **R4.** All testimony is true. (v1 has no liars; the UI states this to the player.)

### Goal
Identify the **culprit** = the suspect who carried the crime item.

Why this model works: location clues and item clues interact through R3, so both dimensions matter. A single clue never settles it, and different clue types combine into real deductions.

### Truth-generation constraints
- The culprit satisfies R3 in the generated world.
- The crime room holds between 2 and 4 suspects at the crime time. Otherwise the case is trivial or ambiguous.

---

## 3. Clue types (formal)

Each clue is a structured object with a `type`, `args`, and a stable `id`. Every clue must evaluate **true** in the hidden world.

| Type | Meaning | Example |
|---|---|---|
| `AT(s, room, t)` | s was in room at time t | Plum was in the Study at 9pm |
| `NOT_AT(s, room, t)` | s was not in room at time t | Green was not in the Kitchen at 8pm |
| `TOGETHER(s1, s2, t)` | same room at t | Peacock and Scarlett were together at 10pm |
| `APART(s1, s2, t)` | different rooms at t | Mustard and White were apart at 9pm |
| `CARRIES(s, item)` | s carried item | Plum carried the rope |
| `NOT_CARRIES(s, item)` | s did not carry item | Green did not carry the candlestick |
| `WITH_CARRIER(s, item, t)` | s was in the same room as whoever carried item at t | Scarlett was with the rope-carrier at 8pm |
| `COUNT(room, t, n)` | exactly n suspects in room at t | Exactly two people were in the Cellar at 10pm |

Implementation notes:
- Each type has: `evaluate(world) -> bool`, `to_constraints(model)` for the solver, `normalize()` for round-trip comparison, and a template renderer.
- Adding a clue type later must not require changing the solver core.

---

## 4. Generation pipeline

```
seed
 -> [1] generate hidden world (code)
 -> [2] enumerate candidate true clues (code)
 -> [3] pick a sufficient clue set; verify with solver (CP-SAT)
 -> [4] minimize: delete clues while the culprit stays entailed
 -> [5] add k red herrings: true clues that are not needed
 -> [6] compute difficulty + per-suspect elimination explanations
 -> [7] write story (LLM) -> round-trip verify -> else template fallback
 -> [8] emit cases/<date>.json
```

### Step details

**[3] Entailment check.** For the clue set C plus rules R1-R3:
- Satisfiable with the true culprit `c` (sanity check).
- For every other suspect `s != c`, `C + R1-R3 + carries(s) == crime_item` is **UNSAT**.

That is: the culprit is the same in *every* consistent world, not merely that one world is unique. Full-world uniqueness is not required.

**[4] Minimality.** Greedy deletion in random order. After it, removing any single core clue must make some other suspect possible again. Core size cap: 12. If exceeded, regenerate with the next sub-seed.

**[5] Red herrings.** 1-3 extra true clues, flagged `"role": "herring"`. They add flavor and keep players honest. The core alone is always sufficient.

**[6a] Difficulty (v1).**
- Preferred: a simple propagation-only "human-style" solver (domain elimination, all-different, R3 propagation). Difficulty = propagation rounds needed; if it can't finish without a hypothetical, tier = `hard`.
- Fallback if that is too costly for day one: `difficulty_score = core_size + 2 * distinct_clue_types`, clearly documented as provisional.
- Tiers: `easy`, `medium`, `hard`. The daily schedule should rotate them (e.g. easier early in the week).

**[6b] Elimination explanations.** For each non-culprit suspect, find a small subset of core clues proving they didn't carry the crime item (greedy deletion with solver calls is fine at this size). Store the `clue_ids`. The UI uses this when a player accuses wrongly: "Plum didn't do it. See clue 3 and clue 5."

**[7] Story layer.** See section 5.

### Determinism
Same seed + same settings file => identical formal case (world, clues, ids, difficulty). Only story text may vary when the LLM is used, and its source is recorded.

---

## 5. Story layer

### Input to the LLM
The setting, entity names, the public crime facts, and the list of verified clues (each with its `id` and structured meaning). Never the culprit's name in the narrative instructions beyond what the clues imply.

### Required output (JSON, validated with Pydantic)
```json
{
  "title": "...",
  "intro": "...",
  "testimonies": [{"clue_id": "c1", "speaker": "Scarlett", "text": "..."}],
  "reveal_template": "..."
}
```

### Hard rules for the story
- Each testimony expresses **exactly one** clue and states **no other** fact about rooms, items, times, or people's whereabouts.
- Use entity names, rooms, and times exactly as given.
- Never reveal or hint at the culprit in the intro.
- Max about 35 words per testimony. Light tone, no gore, no real people or brands.

### Round-trip verification (the fidelity check)
1. A second LLM call receives **only** the testimony texts plus the entity lists. It extracts formal clues in the clue schema.
2. Normalize and compare to the original clue set, per `clue_id`.
3. **Accept only on exact match.**
4. On mismatch, retry up to 3 times, passing back which clue_ids drifted.
5. After 3 failures, use the **deterministic template renderer**. The case always ships.

Record in the case JSON: `story_source: "llm" | "template"`, `story_attempts`, and the model name.

### LLM client (`llm.py`)
- Provider abstraction with ordered failover across free providers (Groq, Gemini, OpenRouter) via OpenAI-compatible endpoints where possible.
- Keys come from env vars. Model ids come from config, **not hardcoded**: free models change often, so check current provider docs when wiring this up.
- Retry with backoff on 429/5xx; on-disk response cache for development (gitignored).
- A `FakeLLM` for tests. The whole test suite must pass with **no keys and no network**.

---

## 6. Case file format (`site/cases/<YYYY-MM-DD>.json`)

This is the contract the finished UI already reads. Generated cases must match it exactly. `speaker` is a suspect id, or `"npc"` for a non-suspect witness (then `speaker_name` is shown). Clue `role` is never shown to the player.

```json
{
  "id": "2026-12-14",
  "number": 7,
  "seed": 12345,
  "difficulty": {"tier": "medium", "score": 11, "method": "propagation"},
  "setting": {"theme": "...", "title": "..."},
  "entities": {
    "suspects": [{"id": "s1", "name": "Odette Vance", "short": "Odette", "initials": "OV", "hue": 12}],
    "rooms":    [{"id": "r1", "name": "Library", "icon": "\ud83d\udcda"}],
    "times":    [{"id": "t1", "label": "8 PM"}],
    "items":    [{"id": "i1", "name": "Candlestick", "icon": "\ud83d\udd6f\ufe0f"}]
  },
  "crime": {"room": "r1", "time": "t2", "item": "i1", "victim": "Lord Ashworth"},
  "rules": ["plain-language R1", "R2", "R3", "R4"],
  "story": {"title": "", "intro": ""},
  "clues": [
    {"id": "c1", "role": "core", "type": "AT", "args": {"s": "s1", "r": "r5", "t": "t2"},
     "speaker": "s1", "speaker_name": "Odette Vance", "text": "At 9 PM, you would have found me in the Study."}
  ],
  "answer_salt": "daily-case-v1",
  "answer_hash": "sha256(answer_salt + culprit_id)",
  "meta": {"story_source": "llm", "story_attempts": 1, "model": "", "generated_at": ""}
}
```

Solution and explanations go in a **separate file**, `site/cases/<date>.solution.json`:
- `culprit`
- `eliminations`: suspect_id -> `[clue_ids]`
- `reveal` text

The page fetches it only after the game ends. This is not security (it's a static site; anyone can read the file), it just prevents accidental spoilers. The case page checks guesses against `answer_hash`.

`site/cases/index.json` maps dates to files, tiers, and case numbers: `{"cases": [{"date": "2026-12-08", "number": 1, "file": "2026-12-08.json", "tier": "medium"}]}`.

`site/cases/demo.js` is only an offline fallback so `index.html` opens from disk. Delete it once you serve over http(s).

---

## 7. The player experience (site/)

> **Status: already built.** `site/index.html`, `site/style.css`, and `site/app.js` are a finished, tested UI that plays the case format in section 6, with one hand-verified sample case. Do **not** redesign or rewrite it. Make the generator emit files the UI reads, and only touch the UI to fix bugs or when the schema changes. The description below documents what exists.

Static HTML + vanilla JS + CSS. No framework, no build step. Mobile-first at 360px width.

### Screens and behavior
- **Case view:** title, intro, public rules (collapsible), the crime facts, clue cards.
- **Notes grid:** suspects x items. Tap to cycle blank / X / check. This is the player's scratchpad and is saved locally. It is essential on phones.
- **Accuse:** pick a suspect. **3 accusations max.**
  - Wrong accusation: show the elimination clues for that suspect (highlight the cards).
  - Right accusation: show the reveal and the share card.
- **Streak and stats:** `localStorage`, wrapped in try/catch, rendering correctly when storage is empty or blocked.
- **Date logic:** player's local date selects the case. If today's file is missing, show the latest available case gracefully.

### Share card (spoiler-free, copy to clipboard)
```
Daily Case #47  [difficulty: 2/3]
Solved in 2 accusations, 4:12
https://<your-site>/
```
No names, no clue content. Emoji for accusation outcomes is fine.

### Accessibility
Never rely on color alone. Tap targets at least 44px. Test on a real phone.

---

## 8. Automation

- **`ci.yml`:** on PR and push, run lint and `make test` (no secrets needed).
- **`generate.yml`:** weekly cron + manual trigger. Runs `make gen DAYS=30` (only fills dates that don't exist yet), runs tests, commits new case files. Uses GitHub secrets for provider keys.
- **`pages.yml`:** deploy `site/` (which contains `cases/`) to GitHub Pages. GitHub Pages' branch mode only serves `/` or `/docs`, so deploy with this Actions workflow instead of renaming the folder.

---

## 9. Evals and published numbers

`make eval` writes `metrics.json` and updates a table in the README (between marker comments).

| Metric | Target | How measured |
|---|---|---|
| Uniqueness | 100% | Solver entailment over N seeds (`make eval` default 100; the 1,000-seed sweep is an optional `slow` test), cross-checked by a second solver. Report the N actually checked. |
| Minimality | 100% | Removing any core clue breaks entailment |
| Generation yield | at least 98% | Seeds that produce a valid case within 20 sub-seed retries |
| Story fidelity (first try) | report honestly | LLM stories passing round-trip on attempt 1, over about 50 cases |
| Template fallback rate | report honestly | Share of cases needing the fallback |
| Difficulty calibration | report honestly | Spearman correlation: difficulty score vs. median human solve time |
| Cost per case | $0.00 | Free-tier providers; record tokens used |

### Human playtest (done by the builder, not by Claude)
8+ people, a mix of puzzle fans and non-fans, on phones. Record solve time, accusations used, and "was it fair?" (yes/no) in `playtest/results.csv`. A script computes the calibration number. If calibration is weak, **publish that and what you changed**. That's more credible than hiding it.

---

## 10. Acceptance criteria (Definition of Done for Day 1)

- [ ] **AC1 Determinism.** Same seed + settings => identical formal case.
- [ ] **AC2 Entailment.** For N seeds (default 100 in `make eval`; 1,000 in the optional `slow` test), each generated case's core clue set entails exactly one culprit, verified by CP-SAT **and** independently by Z3 (Z3 is a dev/test dependency only).
- [ ] **AC3 Minimality.** Removing any core clue leaves at least 2 possible culprits.
- [ ] **AC4 Truthfulness.** Every clue (core and herring) evaluates true in the hidden world.
- [ ] **AC5 Story integrity.** Every `clue_id` appears exactly once in the story; the intro doesn't name the culprit; the template fallback works fully offline.
- [ ] **AC6 Round-trip.** LLM stories are accepted only on exact normalized match.
- [ ] **AC7 Site.** A case is playable end to end at 360px width with only static file requests.
- [ ] **AC8 Fresh clone.** Clone, install, `make test`, `make serve` works in under 5 minutes with **no API keys**.
- [ ] **AC9 README.** Contains: the problem, the pipeline diagram, measured metrics, and a **"What failed or surprised me"** section.
- [ ] **AC10 Evidence.** A screenshot or GIF of the game, and 30 pre-generated cases committed.
- [ ] **AC11 Human explanation.** `docs/MY_EXPLANATION.md` written by the builder (5 lines minimum): why a solver instead of the LLM, what "entailment" means here, and why round-trip verification exists.

---

## 11. Milestones (each leaves the repo in a working state)

**M1: Core engine (tests first).** `schema`, `world`, `clues`, `solver`. Tests for AC1-AC4 written before the implementation.
**M2: Generator.** Minimization, red herrings, difficulty (or provisional fallback), elimination explanations, `make gen`. Template renderer included, so cases are playable with zero LLM.
**M3: Story layer.** `llm.py` with failover and `FakeLLM`, `story.py`, `verify.py`, fallback. AC5 and AC6.
**M4: Integrate the site.** The UI already exists. Point the generator at `site/cases/`, play real generated cases on a phone, fix bugs, run `tests/ui_smoke.js`. AC7.
**M5: Ship.** Workflows, 30 cases, `make eval`, README, screenshot, playtest, `MY_EXPLANATION.md`.

Be honest about scope: M1-M2 is a solid first work session. If time runs short, ship after M4 with template-only stories and add the LLM layer next. Cut features, never tests or the README.

---

## 12. Settings and content

- Settings live in `data/settings/*.json` (theme, room names, item names, name pools, time labels). Start with 3-4 (manor, cruise ship, space station, bakery).
- All names are synthetic. No real people, brands, or places.
- Tone: light and cozy. Not graphic.
- Each case rotates the setting and name pool deterministically from the seed.

---

## 13. Open decisions for the builder

1. Project name and branding.
2. The first 3-4 setting themes.
3. Whether the share card uses emoji for accusation outcomes.
4. The salt for `answer_hash` (any string, kept in the repo; it is not a secret).
