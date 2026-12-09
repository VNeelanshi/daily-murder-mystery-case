from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

N_SUSPECTS = 6
N_ROOMS = 6
N_TIMES = 3
N_ITEMS = 6


class Entities(BaseModel):
    """Ids only; display names come from a setting file (M2)."""

    model_config = ConfigDict(frozen=True)

    suspects: tuple[str, ...]
    rooms: tuple[str, ...]
    times: tuple[str, ...]
    items: tuple[str, ...]


def default_entities() -> Entities:
    return Entities(
        suspects=tuple(f"s{i}" for i in range(1, N_SUSPECTS + 1)),
        rooms=tuple(f"r{i}" for i in range(1, N_ROOMS + 1)),
        times=tuple(f"t{i}" for i in range(1, N_TIMES + 1)),
        items=tuple(f"i{i}" for i in range(1, N_ITEMS + 1)),
    )


class Crime(BaseModel):
    model_config = ConfigDict(frozen=True)

    room: str
    time: str
    item: str


class World(BaseModel):
    """The hidden truth. `location[suspect][time] -> room`, `carries[suspect] -> item`."""

    model_config = ConfigDict(frozen=True)

    location: dict[str, dict[str, str]]
    carries: dict[str, str]

    def room_of(self, suspect: str, time: str) -> str:
        return self.location[suspect][time]

    def carrier_of(self, item: str) -> str:
        for suspect, carried in self.carries.items():
            if carried == item:
                return suspect
        raise KeyError(f"no suspect carries item {item!r}")

    def occupants(self, room: str, time: str) -> list[str]:
        return sorted(s for s, by_time in self.location.items() if by_time[time] == room)


class Scenario(BaseModel):
    model_config = ConfigDict(frozen=True)

    seed: int
    entities: Entities
    crime: Crime
    world: World

    @property
    def culprit(self) -> str:
        return self.world.carrier_of(self.crime.item)


# --- Case file (SPEC section 6): the contract the finished UI reads --------------------------


class _Out(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DifficultyOut(_Out):
    tier: Literal["easy", "medium", "hard"]
    score: int
    method: Literal["provisional", "propagation"]


class SettingOut(_Out):
    theme: str
    title: str


class SuspectOut(_Out):
    id: str
    name: str
    short: str
    initials: str
    hue: int


class RoomOut(_Out):
    id: str
    name: str
    icon: str


class TimeOut(_Out):
    id: str
    label: str


class ItemOut(_Out):
    id: str
    name: str
    icon: str


class EntitiesOut(_Out):
    suspects: list[SuspectOut]
    rooms: list[RoomOut]
    times: list[TimeOut]
    items: list[ItemOut]


class CrimeOut(_Out):
    room: str
    time: str
    item: str
    victim: str


class StoryOut(_Out):
    title: str
    intro: str


class ClueOut(_Out):
    id: str
    role: Literal["core", "herring"]
    type: str
    args: dict[str, str | int]
    speaker: str
    speaker_name: str
    text: str


class MetaOut(_Out):
    story_source: Literal["llm", "template"]
    story_attempts: int
    model: str | None
    generated_at: str


class CaseFile(_Out):
    id: str
    number: int
    seed: int
    difficulty: DifficultyOut
    setting: SettingOut
    entities: EntitiesOut
    crime: CrimeOut
    rules: list[str]
    story: StoryOut
    clues: list[ClueOut]
    answer_salt: str
    answer_hash: str
    meta: MetaOut


class Solution(_Out):
    culprit: str
    eliminations: dict[str, list[str]]
    reveal: str
