from __future__ import annotations

import random

from .schema import StoryOut
from .settings import Setting


def template_story(
    setting: Setting,
    rng: random.Random,
    *,
    place: str,
    victim: str,
    npc: str,
    room: str,
    time: str,
    item: str,
) -> StoryOut:
    """Deterministic, offline story. Never names a suspect, so it cannot hint at the culprit."""
    intro = rng.choice(setting.intro_templates).format(
        victim=victim, room=room, time=time, item=item.lower(), npc=npc, place=place
    )
    return StoryOut(title=f"The {item} at {place}", intro=intro)


def template_reveal(setting: Setting, *, culprit: str, item: str, room: str, time: str) -> str:
    return setting.reveal_template.format(
        culprit=culprit, item=item.lower(), room=room, time=time
    )
