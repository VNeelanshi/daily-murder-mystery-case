from __future__ import annotations

from collections.abc import Sequence

from ortools.sat.python import cp_model

from .clues import Clue
from .schema import Crime, Entities, World


class _Context:
    """Boolean encoding of the hidden world: in_room[s,t,r] and carry[s,i], plus rules R1-R3."""

    def __init__(self, entities: Entities, crime: Crime | None) -> None:
        self.model = cp_model.CpModel()
        self.entities = entities
        e = entities
        self._room = {
            (s, t, r): self.model.new_bool_var(f"in_{s}_{t}_{r}")
            for s in e.suspects
            for t in e.times
            for r in e.rooms
        }
        self._carry = {
            (s, i): self.model.new_bool_var(f"carry_{s}_{i}") for s in e.suspects for i in e.items
        }
        for s in e.suspects:  # R2
            for t in e.times:
                self.model.add_exactly_one([self._room[s, t, r] for r in e.rooms])
            self.model.add_exactly_one([self._carry[s, i] for i in e.items])  # R1
        for i in e.items:  # R1
            self.model.add_exactly_one([self._carry[s, i] for s in e.suspects])
        if crime is not None:  # R3
            for s in e.suspects:
                self.model.add_implication(
                    self._carry[s, crime.item], self._room[s, crime.time, crime.room]
                )

    def in_room(self, suspect: str, time: str, room: str) -> cp_model.IntVar:
        return self._room[suspect, time, room]

    def carry(self, suspect: str, item: str) -> cp_model.IntVar:
        return self._carry[suspect, item]


def _solve(model: cp_model.CpModel) -> cp_model.CpSolver | None:
    """The solver holding a solution, or None if the model is infeasible."""
    solver = cp_model.CpSolver()
    # Feasibility only, on tiny models: one worker avoids thread start-up cost per solve.
    solver.parameters.num_workers = 1
    status = solver.solve(model)
    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return solver
    if status == cp_model.INFEASIBLE:
        return None
    raise RuntimeError(f"CP-SAT returned unexpected status {status}")


def _build(entities: Entities, crime: Crime | None, clues: Sequence[Clue]) -> _Context:
    ctx = _Context(entities, crime)
    for clue in clues:
        clue.to_constraints(ctx)
    return ctx


def possible_culprits(entities: Entities, crime: Crime, clues: Sequence[Clue]) -> set[str]:
    """Suspects who carry the crime item in at least one world consistent with R1-R3 + clues."""
    ctx = _build(entities, crime, clues)
    possible: set[str] = set()
    # Each solution names one carrier of the crime item; ban it and ask again. This finds every
    # possible culprit in (number of culprits + 1) solves, so a unique answer costs two.
    while (solver := _solve(ctx.model)) is not None:
        carrier = next(
            s for s in entities.suspects if solver.boolean_value(ctx.carry(s, crime.item))
        )
        possible.add(carrier)
        ctx.model.add(ctx.carry(carrier, crime.item) == 0)
    return possible


def entails_culprit(entities: Entities, crime: Crime, clues: Sequence[Clue]) -> str | None:
    """The culprit if every consistent world agrees on one, else None."""
    possible = possible_culprits(entities, crime, clues)
    return next(iter(possible)) if len(possible) == 1 else None


def satisfiable_with_world(
    entities: Entities, crime: Crime | None, clues: Sequence[Clue], world: World
) -> bool:
    """Is `world` consistent with R1, R2 (and R3 when `crime` is given) plus all clues?"""
    ctx = _build(entities, crime, clues)
    for s in entities.suspects:
        for t in entities.times:
            ctx.model.add(ctx.in_room(s, t, world.room_of(s, t)) == 1)
        ctx.model.add(ctx.carry(s, world.carries[s]) == 1)
    return _solve(ctx.model) is not None


def suspect_possible(
    entities: Entities, crime: Crime, clues: Sequence[Clue], suspect: str
) -> bool:
    """Can `suspect` carry the crime item in some world consistent with R1-R3 + clues?"""
    ctx = _build(entities, crime, clues)
    ctx.model.add(ctx.carry(suspect, crime.item) == 1)
    return _solve(ctx.model) is not None
