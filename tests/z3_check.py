"""Independent Z3 encoding of the puzzle. It reads clue fields directly and never calls
`Clue.to_constraints`, so a bug in the CP-SAT encoding cannot hide here."""

from __future__ import annotations

from collections.abc import Sequence

import z3

from dailycase.clues import Clue
from dailycase.schema import Crime, Entities


def z3_possible_culprits(entities: Entities, crime: Crime, clues: Sequence[Clue]) -> set[str]:
    S, R, ITEMS = entities.suspects, entities.rooms, entities.items
    loc = {(s, t): z3.Int(f"loc_{s}_{t}") for s in S for t in entities.times}
    car = {s: z3.Int(f"car_{s}") for s in S}

    solver = z3.Solver()
    for v in loc.values():
        solver.add(v >= 0, v < len(R))
    for v in car.values():
        solver.add(v >= 0, v < len(ITEMS))
    solver.add(z3.Distinct(*car.values()))
    item_idx = ITEMS.index(crime.item)
    for s in S:
        solver.add(z3.Implies(car[s] == item_idx, loc[(s, crime.time)] == R.index(crime.room)))

    for clue in clues:
        d = clue.model_dump()
        match d["type"]:
            case "AT":
                solver.add(loc[(d["s"], d["t"])] == R.index(d["r"]))
            case "NOT_AT":
                solver.add(loc[(d["s"], d["t"])] != R.index(d["r"]))
            case "TOGETHER":
                solver.add(loc[(d["s1"], d["t"])] == loc[(d["s2"], d["t"])])
            case "APART":
                solver.add(loc[(d["s1"], d["t"])] != loc[(d["s2"], d["t"])])
            case "CARRIES":
                solver.add(car[d["s"]] == ITEMS.index(d["i"]))
            case "NOT_CARRIES":
                solver.add(car[d["s"]] != ITEMS.index(d["i"]))
            case "WITH_CARRIER":
                carried = ITEMS.index(d["i"])
                speaker_room = loc[(d["s"], d["t"])]
                solver.add(
                    z3.Or(*[z3.And(car[k] == carried, loc[(k, d["t"])] == speaker_room) for k in S])
                )
            case "COUNT":
                solver.add(
                    z3.Sum([z3.If(loc[(s, d["t"])] == R.index(d["r"]), 1, 0) for s in S]) == d["n"]
                )
            case other:
                raise ValueError(f"z3_check: unknown clue type {other!r}")

    possible: set[str] = set()
    for s in S:
        solver.push()
        solver.add(car[s] == item_idx)
        if solver.check() == z3.sat:
            possible.add(s)
        solver.pop()
    return possible
