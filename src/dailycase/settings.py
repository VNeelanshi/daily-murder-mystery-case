from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, ConfigDict

SETTINGS_DIR = Path(__file__).resolve().parents[2] / "data" / "settings"


class Named(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    icon: str


class PersonName(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    short: str


class Setting(BaseModel):
    """A themed pool. Each case samples 6 rooms, 6 items, 6 suspects and one time set."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    theme: str
    places: list[str]
    rooms: list[Named]
    items: list[Named]
    time_sets: list[list[str]]
    suspects: list[PersonName]
    victims: list[str]
    npcs: list[str]
    intro_templates: list[str]  # placeholders: {victim} {room} {time} {item} {npc} {place}
    reveal_template: str  # placeholders: {culprit} {item} {room} {time}


def load_settings(directory: Path = SETTINGS_DIR) -> list[Setting]:
    """All settings in `directory`, sorted by theme so selection by index is deterministic."""
    settings = [
        Setting.model_validate_json(path.read_text(encoding="utf-8"))
        for path in sorted(directory.glob("*.json"))
    ]
    if not settings:
        raise FileNotFoundError(f"no setting files found in {directory}")
    return sorted(settings, key=lambda s: s.theme)
