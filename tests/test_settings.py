from __future__ import annotations

from dailycase.settings import SETTINGS_DIR, Setting, load_settings

SETTINGS = load_settings()


def test_settings_dir_exists_and_has_the_four_themes() -> None:
    assert SETTINGS_DIR.is_dir()
    assert {s.theme for s in SETTINGS} == {"manor", "cruise", "station", "bakery"}


def test_load_order_is_sorted_by_theme() -> None:
    themes = [s.theme for s in SETTINGS]
    assert themes == sorted(themes)


def test_pools_are_large_enough_to_sample_a_case() -> None:
    for s in SETTINGS:
        assert len(s.rooms) >= 6, s.theme
        assert len(s.items) >= 6, s.theme
        assert len(s.suspects) >= 8, s.theme
        assert s.places and s.victims and s.npcs and s.intro_templates, s.theme
        assert s.time_sets and all(len(ts) == 3 for ts in s.time_sets), s.theme


def test_no_duplicates_or_blanks_within_a_pool() -> None:
    for s in SETTINGS:
        for label, values in {
            "rooms": [r.name for r in s.rooms],
            "items": [i.name for i in s.items],
            "suspects": [p.name for p in s.suspects],
            "shorts": [p.short for p in s.suspects],
        }.items():
            assert all(v.strip() for v in values), f"{s.theme} {label} has a blank"
            assert len(set(values)) == len(values), f"{s.theme} {label} has duplicates"
        assert all(r.icon for r in s.rooms) and all(i.icon for i in s.items), s.theme
        for ts in s.time_sets:
            assert len(set(ts)) == 3, f"{s.theme} repeats a time label in {ts}"


def test_short_name_is_the_first_word_of_the_full_name() -> None:
    for s in SETTINGS:
        for p in s.suspects:
            assert p.name.split()[0] == p.short, f"{s.theme}: {p.name!r} vs {p.short!r}"


def test_suspect_names_never_appear_in_other_pools() -> None:
    """The template intro mentions place, victim, npc and rooms; none may contain a suspect's
    name part, or the intro could accidentally name the culprit."""
    for s in SETTINGS:
        other_text = " ".join(
            [*s.places, *s.victims, *s.npcs, *(r.name for r in s.rooms), *s.intro_templates]
        ).lower()
        for p in s.suspects:
            for part in p.name.split():
                assert part.lower() not in other_text, f"{s.theme}: {part!r} appears outside names"


def _format_all(s: Setting) -> list[str]:
    values = dict(
        victim=s.victims[0],
        room=s.rooms[0].name,
        time=s.time_sets[0][0],
        item=s.items[0].name,
        npc=s.npcs[0],
        place=s.places[0],
    )
    return [t.format(**values) for t in s.intro_templates]


def test_intro_templates_use_only_known_placeholders() -> None:
    for s in SETTINGS:
        assert all(text.strip() for text in _format_all(s)), s.theme


def test_reveal_template_uses_only_known_placeholders() -> None:
    for s in SETTINGS:
        text = s.reveal_template.format(culprit="X", item="y", room="z", time="t")
        assert "X" in text, f"{s.theme}: reveal must name the culprit"
