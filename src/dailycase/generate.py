from __future__ import annotations

import argparse
import hashlib
import os
import random
from collections.abc import Sequence
from datetime import date
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from .clues import Carries, Clue, enumerate_true_clues
from .difficulty import difficulty_for
from .llm import (
    DEFAULT_CACHE_DIR,
    DEFAULT_CONFIG_PATH,
    LLMClient,
    LLMError,
    build_client,
    load_config,
)
from .schema import (
    N_ITEMS,
    N_ROOMS,
    N_SUSPECTS,
    CaseFile,
    ClueOut,
    CrimeOut,
    EntitiesOut,
    ItemOut,
    MetaOut,
    RoomOut,
    Scenario,
    SettingOut,
    Solution,
    StoryOut,
    SuspectOut,
    TimeOut,
)
from .settings import Setting, load_settings
from .solver import possible_culprits, suspect_possible
from .story import (
    CULPRIT_PLACEHOLDER,
    story_facts,
    template_reveal,
    template_story,
    write_story,
)
from .world import generate_world

LAUNCH_DATE = date(2026, 12, 8)
ANSWER_SALT = "daily-case-v1"
MAX_CORE_CLUES = 12
MAX_SUBSEEDS = 20
MIN_HERRINGS = 1
MAX_HERRINGS = 3
SUSPECT_HUES = (12, 48, 150, 200, 275, 330)
DEFAULT_OUT_DIR = Path(__file__).resolve().parents[2] / "site" / "cases"

RULES_TEMPLATE = (
    "Each guest carried exactly one item, and no two guests carried the same one.",
    "At each hour, each guest was in exactly one room. Rooms can hold several guests.",
    "Whoever carried the {item} was in the {room} at {time}.",
    "Everyone’s testimony is true.",
)


class GenerationError(RuntimeError):
    pass


class FormalCase(BaseModel):
    """Everything the solver decided; no prose. `attempt` is the sub-seed that succeeded."""

    model_config = ConfigDict(frozen=True)

    seed: int
    attempt: int
    scenario: Scenario
    core: list[Clue]
    herrings: list[Clue]


def _hash_int(text: str) -> int:
    """Stable across processes (unlike hash()); 48 bits keeps it a safe JSON integer."""
    return int.from_bytes(hashlib.sha256(text.encode("utf-8")).digest()[:6], "big")


def _rng(seed: int, label: str) -> random.Random:
    return random.Random(_hash_int(f"{seed}:{label}"))


def _subseed(seed: int, attempt: int) -> int:
    return seed if attempt == 0 else _hash_int(f"{seed}:attempt:{attempt}")


def seed_for_date(case_date: date) -> int:
    return _hash_int(f"dailycase-v1:{case_date.isoformat()}")


def case_number(case_date: date) -> int:
    return (case_date - LAUNCH_DATE).days + 1


def _gives_away_culprit(clue: Clue, scenario: Scenario) -> bool:
    """A direct "culprit carried the crime item" clue would make the puzzle a one-liner."""
    return (
        isinstance(clue, Carries)
        and clue.s == scenario.culprit
        and clue.i == scenario.crime.item
    )


def _entails(scenario: Scenario, clues: Sequence[Clue]) -> bool:
    got = possible_culprits(scenario.entities, scenario.crime, clues)
    return got == {scenario.culprit}


def _shortest_entailing_prefix(scenario: Scenario, pool: list[Clue]) -> list[Clue] | None:
    """Entailment only gets stronger as clues are added, so binary-search the prefix length."""
    if not _entails(scenario, pool):
        return None
    lo, hi = 0, len(pool)
    while lo < hi:
        mid = (lo + hi) // 2
        if _entails(scenario, pool[:mid]):
            hi = mid
        else:
            lo = mid + 1
    return pool[:lo]


def _minimize(scenario: Scenario, core: list[Clue], rng: random.Random) -> list[Clue]:
    """Greedy deletion in random order; afterwards no single clue can be removed."""
    for clue in rng.sample(core, len(core)):
        trial = [c for c in core if c is not clue]
        if _entails(scenario, trial):
            core = trial
    return core


def generate_formal(seed: int) -> FormalCase:
    last_problem = "no attempt ran"
    for attempt in range(MAX_SUBSEEDS):
        sub = _subseed(seed, attempt)
        scenario = generate_world(sub)
        rng = _rng(sub, "clues")
        pool = [
            c
            for c in enumerate_true_clues(scenario.entities, scenario.world)
            if not _gives_away_culprit(c, scenario)
        ]
        rng.shuffle(pool)

        prefix = _shortest_entailing_prefix(scenario, pool)
        if prefix is None:
            last_problem = "true clues do not entail the culprit"
            continue
        core = _minimize(scenario, prefix, rng)
        if len(core) > MAX_CORE_CLUES:
            last_problem = f"core has {len(core)} clues, cap is {MAX_CORE_CLUES}"
            continue

        core_keys = {c.normalize() for c in core}
        spare = [c for c in pool if c.normalize() not in core_keys]
        herrings = rng.sample(spare, rng.randint(MIN_HERRINGS, MAX_HERRINGS))
        return FormalCase(
            seed=seed, attempt=attempt, scenario=scenario, core=core, herrings=herrings
        )
    raise GenerationError(
        f"seed {seed}: no valid case in {MAX_SUBSEEDS} sub-seeds (last problem: {last_problem})"
    )


def compute_eliminations(formal: FormalCase) -> dict[str, list[Clue]]:
    """For each non-culprit, a minimal subset of the core that rules them out."""
    sc = formal.scenario
    result: dict[str, list[Clue]] = {}
    for suspect in sc.entities.suspects:
        if suspect == sc.culprit:
            continue
        subset = list(formal.core)
        for clue in formal.core:
            trial = [c for c in subset if c is not clue]
            if not suspect_possible(sc.entities, sc.crime, trial, suspect):
                subset = trial
        result[suspect] = subset
    return result


def _subjects(clue: Clue) -> set[str]:
    return {getattr(clue, k) for k in ("s", "s1", "s2") if hasattr(clue, k)}


def build_case(
    seed: int,
    case_date: date,
    settings: Sequence[Setting],
    llm: LLMClient | None = None,
) -> tuple[CaseFile, Solution]:
    formal = generate_formal(seed)
    sc = formal.scenario
    rng = _rng(seed, "layout")

    setting = settings[rng.randrange(len(settings))]
    rooms = rng.sample(setting.rooms, N_ROOMS)
    items = rng.sample(setting.items, N_ITEMS)
    people = rng.sample(setting.suspects, N_SUSPECTS)
    times = rng.choice(setting.time_sets)
    place = rng.choice(setting.places)
    victim = rng.choice(setting.victims)
    npc = rng.choice(setting.npcs)

    suspects_out = [
        SuspectOut(
            id=sid,
            name=p.name,
            short=p.short,
            initials="".join(w[0] for w in p.name.split()[:2]).upper(),
            hue=SUSPECT_HUES[i],
        )
        for i, (sid, p) in enumerate(zip(sc.entities.suspects, people, strict=True))
    ]
    rooms_out = [
        RoomOut(id=rid, name=r.name, icon=r.icon)
        for rid, r in zip(sc.entities.rooms, rooms, strict=True)
    ]
    times_out = [TimeOut(id=tid, label=t) for tid, t in zip(sc.entities.times, times, strict=True)]
    items_out = [
        ItemOut(id=iid, name=i.name, icon=i.icon)
        for iid, i in zip(sc.entities.items, items, strict=True)
    ]
    room_name = {r.id: r.name for r in rooms_out}[sc.crime.room]
    time_label = {t.id: t.label for t in times_out}[sc.crime.time]
    item_name = {i.id: i.name for i in items_out}[sc.crime.item]
    culprit_name = {s.id: s.name for s in suspects_out}[sc.culprit]

    labels = {s.id: s.short for s in suspects_out}
    labels |= {r.id: r.name for r in rooms_out}
    labels |= {t.id: t.label for t in times_out}
    labels |= {i.id: i.name.lower() for i in items_out}

    story = template_story(
        setting, rng, place=place, victim=victim, npc=npc,
        room=room_name, time=time_label, item=item_name,
    )  # fmt: skip

    ordered: list[tuple[Clue, str]] = [(c, "core") for c in formal.core]
    ordered += [(c, "herring") for c in formal.herrings]
    rng.shuffle(ordered)

    clues_out: list[ClueOut] = []
    clue_ids: dict[tuple[str | int, ...], str] = {}
    clue_by_id: dict[str, Clue] = {}
    for n, (clue, role) in enumerate(ordered, start=1):
        clue_id = f"c{n}"
        clue_ids[clue.normalize()] = clue_id
        clue_by_id[clue_id] = clue
        if clue.type == "COUNT":
            speaker, speaker_name = "npc", npc
        else:
            options = [s.id for s in suspects_out if s.id not in _subjects(clue)]
            speaker = rng.choice(options)
            speaker_name = next(s.name for s in suspects_out if s.id == speaker)
        clues_out.append(
            ClueOut(
                id=clue_id,
                role=role,  # type: ignore[arg-type]
                type=clue.type,
                args=clue.model_dump(exclude={"type"}),
                speaker=speaker,
                speaker_name=speaker_name,
                text=clue.render(labels),
            )
        )

    eliminations = {
        suspect: sorted((clue_ids[c.normalize()] for c in subset), key=lambda i: int(i[1:]))
        for suspect, subset in compute_eliminations(formal).items()
    }

    generated_at = f"{case_date.isoformat()}T00:00:00Z"  # fixed, so output stays deterministic
    case = CaseFile(
        id=case_date.isoformat(),
        number=case_number(case_date),
        seed=seed,
        difficulty=difficulty_for(formal.core),
        setting=SettingOut(theme=setting.theme, title=story.title),
        entities=EntitiesOut(
            suspects=suspects_out, rooms=rooms_out, times=times_out, items=items_out
        ),
        crime=CrimeOut(room=sc.crime.room, time=sc.crime.time, item=sc.crime.item, victim=victim),
        rules=[
            r.format(item=item_name.lower(), room=room_name, time=time_label)
            for r in RULES_TEMPLATE
        ],
        story=story,
        clues=clues_out,
        answer_salt=ANSWER_SALT,
        answer_hash=hashlib.sha256((ANSWER_SALT + sc.culprit).encode("utf-8")).hexdigest(),
        meta=MetaOut(
            story_source="template", story_attempts=0, model=None, generated_at=generated_at
        ),
    )
    solution = Solution(
        culprit=sc.culprit,
        eliminations=eliminations,
        reveal=template_reveal(
            setting, culprit=culprit_name, item=item_name, room=room_name, time=time_label
        ),
    )
    if llm is None:
        return case, solution

    # The LLM may replace prose only: clue text, title, intro and the reveal line. Every other
    # field above was fixed by code, and write_story rejects any reply that disturbs the clues.
    facts = story_facts(case, sc.culprit, clue_by_id, place=place, npc_name=npc)
    result = write_story(facts, clue_by_id, llm)
    if result.story is None:
        meta = MetaOut(
            story_source="template",
            story_attempts=result.attempts,
            model=None,
            generated_at=generated_at,
        )
        return case.model_copy(update={"meta": meta}), solution
    texts = {t.clue_id: t.text for t in result.story.testimonies}
    case = case.model_copy(
        update={
            "clues": [c.model_copy(update={"text": texts[c.id]}) for c in case.clues],
            "story": StoryOut(title=result.story.title, intro=result.story.intro),
            "setting": SettingOut(theme=setting.theme, title=result.story.title),
            "meta": MetaOut(
                story_source="llm",
                story_attempts=result.attempts,
                model=result.model,
                generated_at=generated_at,
            ),
        }
    )
    reveal = result.story.reveal_template.replace(CULPRIT_PLACEHOLDER, culprit_name)
    return case, solution.model_copy(update={"reveal": reveal})


def main(argv: Sequence[str] | None = None, *, llm_override: LLMClient | None = None) -> int:
    from .publish import publish_days  # local import: publish depends on this module

    parser = argparse.ArgumentParser(description="Generate missing daily case files.")
    parser.add_argument("--days", type=int, default=30, help="how many days from --start")
    parser.add_argument("--start", type=date.fromisoformat, default=None, help="YYYY-MM-DD")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--llm", action="store_true", help="write stories with an LLM")
    parser.add_argument("--llm-config", type=Path, default=DEFAULT_CONFIG_PATH)
    args = parser.parse_args(argv)
    if args.days < 1:
        parser.error("--days must be at least 1")

    llm: LLMClient | None = None
    if args.llm:
        try:
            llm = llm_override or build_client(
                load_config(args.llm_config), os.environ, cache_dir=DEFAULT_CACHE_DIR
            )
        except (LLMError, OSError, ValueError) as exc:
            parser.error(str(exc))

    start = args.start or date.today()  # wall clock only here, at the CLI edge
    written = publish_days(start, args.days, args.out, load_settings(), llm)
    print(f"wrote {len(written)} new case(s) to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
