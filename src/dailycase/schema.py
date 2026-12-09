from __future__ import annotations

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
