from __future__ import annotations

from collections.abc import Mapping
from itertools import combinations
from typing import Annotated, Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field

from .schema import Entities, World


class ConstraintContext(Protocol):
    """What a clue may touch when encoding itself; keeps clues independent of solver internals."""

    model: Any
    entities: Entities

    def in_room(self, suspect: str, time: str, room: str) -> Any: ...

    def carry(self, suspect: str, item: str) -> Any: ...


def _label(labels: Mapping[str, str], key: str) -> str:
    return labels.get(key, key)


class _ClueBase(BaseModel):
    model_config = ConfigDict(frozen=True)

    type: str

    def evaluate(self, world: World) -> bool:
        raise NotImplementedError

    def to_constraints(self, ctx: ConstraintContext) -> None:
        raise NotImplementedError

    def normalize(self) -> tuple[str | int, ...]:
        """Canonical form for round-trip comparison; symmetric clues sort their pair."""
        raise NotImplementedError

    def render(self, labels: Mapping[str, str]) -> str:
        raise NotImplementedError


class At(_ClueBase):
    type: Literal["AT"] = "AT"
    s: str
    r: str
    t: str

    def evaluate(self, world: World) -> bool:
        return world.room_of(self.s, self.t) == self.r

    def to_constraints(self, ctx: ConstraintContext) -> None:
        ctx.model.add(ctx.in_room(self.s, self.t, self.r) == 1)

    def normalize(self) -> tuple[str | int, ...]:
        return (self.type, self.s, self.r, self.t)

    def render(self, labels: Mapping[str, str]) -> str:
        s, r, t = (_label(labels, k) for k in (self.s, self.r, self.t))
        return f"{s} was in the {r} at {t}."


class NotAt(_ClueBase):
    type: Literal["NOT_AT"] = "NOT_AT"
    s: str
    r: str
    t: str

    def evaluate(self, world: World) -> bool:
        return world.room_of(self.s, self.t) != self.r

    def to_constraints(self, ctx: ConstraintContext) -> None:
        ctx.model.add(ctx.in_room(self.s, self.t, self.r) == 0)

    def normalize(self) -> tuple[str | int, ...]:
        return (self.type, self.s, self.r, self.t)

    def render(self, labels: Mapping[str, str]) -> str:
        s, r, t = (_label(labels, k) for k in (self.s, self.r, self.t))
        return f"{s} was not in the {r} at {t}."


class Together(_ClueBase):
    type: Literal["TOGETHER"] = "TOGETHER"
    s1: str
    s2: str
    t: str

    def evaluate(self, world: World) -> bool:
        return world.room_of(self.s1, self.t) == world.room_of(self.s2, self.t)

    def to_constraints(self, ctx: ConstraintContext) -> None:
        for room in ctx.entities.rooms:
            ctx.model.add(
                ctx.in_room(self.s1, self.t, room) == ctx.in_room(self.s2, self.t, room)
            )

    def normalize(self) -> tuple[str | int, ...]:
        a, b = sorted((self.s1, self.s2))
        return (self.type, a, b, self.t)

    def render(self, labels: Mapping[str, str]) -> str:
        a, b, t = (_label(labels, k) for k in (self.s1, self.s2, self.t))
        return f"{a} and {b} were together at {t}."


class Apart(_ClueBase):
    type: Literal["APART"] = "APART"
    s1: str
    s2: str
    t: str

    def evaluate(self, world: World) -> bool:
        return world.room_of(self.s1, self.t) != world.room_of(self.s2, self.t)

    def to_constraints(self, ctx: ConstraintContext) -> None:
        for room in ctx.entities.rooms:
            ctx.model.add(
                ctx.in_room(self.s1, self.t, room) + ctx.in_room(self.s2, self.t, room) <= 1
            )

    def normalize(self) -> tuple[str | int, ...]:
        a, b = sorted((self.s1, self.s2))
        return (self.type, a, b, self.t)

    def render(self, labels: Mapping[str, str]) -> str:
        a, b, t = (_label(labels, k) for k in (self.s1, self.s2, self.t))
        return f"{a} and {b} were in different rooms at {t}."


class Carries(_ClueBase):
    type: Literal["CARRIES"] = "CARRIES"
    s: str
    i: str

    def evaluate(self, world: World) -> bool:
        return world.carries[self.s] == self.i

    def to_constraints(self, ctx: ConstraintContext) -> None:
        ctx.model.add(ctx.carry(self.s, self.i) == 1)

    def normalize(self) -> tuple[str | int, ...]:
        return (self.type, self.s, self.i)

    def render(self, labels: Mapping[str, str]) -> str:
        return f"{_label(labels, self.s)} carried the {_label(labels, self.i)}."


class NotCarries(_ClueBase):
    type: Literal["NOT_CARRIES"] = "NOT_CARRIES"
    s: str
    i: str

    def evaluate(self, world: World) -> bool:
        return world.carries[self.s] != self.i

    def to_constraints(self, ctx: ConstraintContext) -> None:
        ctx.model.add(ctx.carry(self.s, self.i) == 0)

    def normalize(self) -> tuple[str | int, ...]:
        return (self.type, self.s, self.i)

    def render(self, labels: Mapping[str, str]) -> str:
        return f"{_label(labels, self.s)} did not carry the {_label(labels, self.i)}."


class WithCarrier(_ClueBase):
    type: Literal["WITH_CARRIER"] = "WITH_CARRIER"
    s: str
    i: str
    t: str

    def evaluate(self, world: World) -> bool:
        carrier = world.carrier_of(self.i)
        return world.room_of(self.s, self.t) == world.room_of(carrier, self.t)

    def to_constraints(self, ctx: ConstraintContext) -> None:
        # R1 guarantees exactly one carrier, so "carrier in room r => speaker in room r" suffices.
        for k in ctx.entities.suspects:
            for room in ctx.entities.rooms:
                ctx.model.add_bool_or(
                    [
                        ctx.carry(k, self.i).negated(),
                        ctx.in_room(k, self.t, room).negated(),
                        ctx.in_room(self.s, self.t, room),
                    ]
                )

    def normalize(self) -> tuple[str | int, ...]:
        return (self.type, self.s, self.i, self.t)

    def render(self, labels: Mapping[str, str]) -> str:
        s, i, t = (_label(labels, k) for k in (self.s, self.i, self.t))
        return f"{s} was in the same room as whoever carried the {i} at {t}."


class Count(_ClueBase):
    type: Literal["COUNT"] = "COUNT"
    r: str
    t: str
    n: int

    def evaluate(self, world: World) -> bool:
        return len(world.occupants(self.r, self.t)) == self.n

    def to_constraints(self, ctx: ConstraintContext) -> None:
        ctx.model.add(
            sum(ctx.in_room(s, self.t, self.r) for s in ctx.entities.suspects) == self.n
        )

    def normalize(self) -> tuple[str | int, ...]:
        return (self.type, self.r, self.t, self.n)

    def render(self, labels: Mapping[str, str]) -> str:
        r, t = _label(labels, self.r), _label(labels, self.t)
        if self.n == 0:
            return f"No one was in the {r} at {t}."
        people = "person" if self.n == 1 else "people"
        return f"Exactly {self.n} {people} were in the {r} at {t}."


Clue = Annotated[
    At | NotAt | Together | Apart | Carries | NotCarries | WithCarrier | Count,
    Field(discriminator="type"),
]


def _sort_key(clue: _ClueBase) -> tuple[str, ...]:
    return tuple(str(x) for x in clue.normalize())


def enumerate_true_clues(entities: Entities, world: World) -> list[Clue]:
    """Every clue true in the hidden world, in a stable order (sorted by `normalize()`)."""
    out: list[Clue] = []
    for s in entities.suspects:
        for t in entities.times:
            for r in entities.rooms:
                out.append(At(s=s, r=r, t=t) if world.room_of(s, t) == r else NotAt(s=s, r=r, t=t))
        for i in entities.items:
            out.append(Carries(s=s, i=i) if world.carries[s] == i else NotCarries(s=s, i=i))
    for t in entities.times:
        for s1, s2 in combinations(entities.suspects, 2):
            same = world.room_of(s1, t) == world.room_of(s2, t)
            out.append(Together(s1=s1, s2=s2, t=t) if same else Apart(s1=s1, s2=s2, t=t))
        for r in entities.rooms:
            out.append(Count(r=r, t=t, n=len(world.occupants(r, t))))
        for s in entities.suspects:
            for i in entities.items:
                clue = WithCarrier(s=s, i=i, t=t)
                if clue.evaluate(world):
                    out.append(clue)
    return sorted(out, key=_sort_key)
