from __future__ import annotations

import random

from .schema import Crime, Entities, Scenario, World, default_entities

MIN_CRIME_ROOM_OCCUPANTS = 2
MAX_CRIME_ROOM_OCCUPANTS = 4
MAX_ATTEMPTS = 1000


def _draw(rng: random.Random, entities: Entities) -> tuple[Crime, World]:
    items = list(entities.items)
    rng.shuffle(items)
    carries = dict(zip(entities.suspects, items, strict=True))
    location = {
        s: {t: rng.choice(entities.rooms) for t in entities.times} for s in entities.suspects
    }
    world = World(location=location, carries=carries)
    crime_time = rng.choice(entities.times)
    crime_item = rng.choice(entities.items)
    # R3 holds by construction: the crime room is wherever the carrier actually was.
    crime_room = world.room_of(world.carrier_of(crime_item), crime_time)
    return Crime(room=crime_room, time=crime_time, item=crime_item), world


def generate_world(seed: int) -> Scenario:
    """Deterministic in `seed`: one local Random, redrawn until the occupancy rule holds."""
    rng = random.Random(seed)
    entities = default_entities()
    for _ in range(MAX_ATTEMPTS):
        crime, world = _draw(rng, entities)
        n = len(world.occupants(crime.room, crime.time))
        if MIN_CRIME_ROOM_OCCUPANTS <= n <= MAX_CRIME_ROOM_OCCUPANTS:
            return Scenario(seed=seed, entities=entities, crime=crime, world=world)
    raise RuntimeError(
        f"seed {seed}: no world with a {MIN_CRIME_ROOM_OCCUPANTS}-{MAX_CRIME_ROOM_OCCUPANTS} "
        f"person crime room in {MAX_ATTEMPTS} draws"
    )


def check_world(scenario: Scenario) -> list[str]:
    """Return human-readable violations of R1-R3 and the crime-room occupancy rule."""
    e, crime, world = scenario.entities, scenario.crime, scenario.world
    where = f"seed {scenario.seed}"
    problems: list[str] = []

    # R1
    if set(world.carries) != set(e.suspects):
        problems.append(f"{where}: R1 carries must list exactly the suspects")
    carried = sorted(world.carries.values())
    if carried != sorted(e.items):
        problems.append(f"{where}: R1 items {carried} are not a bijection onto {list(e.items)}")

    # R2
    complete = True
    for s in e.suspects:
        by_time = world.location.get(s, {})
        for t in e.times:
            room = by_time.get(t)
            if room is None:
                problems.append(f"{where}: R2 {s} has no room at {t}")
                complete = False
            elif room not in e.rooms:
                problems.append(f"{where}: R2 {s} at {t} is in unknown room {room!r}")
                complete = False

    # R3
    for s, item in world.carries.items():
        if item == crime.item:
            room = world.location.get(s, {}).get(crime.time)
            if room != crime.room:
                problems.append(
                    f"{where}: R3 culprit {s} was in {room!r} at {crime.time}, not {crime.room}"
                )

    # Truth-generation occupancy rule
    if complete:
        n = len(world.occupants(crime.room, crime.time))
        if not MIN_CRIME_ROOM_OCCUPANTS <= n <= MAX_CRIME_ROOM_OCCUPANTS:
            problems.append(
                f"{where}: crime room {crime.room} holds {n} at {crime.time}, "
                f"need {MIN_CRIME_ROOM_OCCUPANTS}-{MAX_CRIME_ROOM_OCCUPANTS}"
            )
    return problems
