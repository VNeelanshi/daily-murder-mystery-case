from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from dailycase.generate import build_case, main, seed_for_date
from dailycase.publish import publish_days, rebuild_index
from dailycase.schema import CaseFile
from dailycase.settings import load_settings

SETTINGS = load_settings()
START = date(2026, 12, 9)


def test_writes_case_and_solution_files_and_index(tmp_path: Path) -> None:
    written = publish_days(START, 3, tmp_path, SETTINGS)
    assert written == [date(2026, 12, 9), date(2026, 12, 10), date(2026, 12, 11)]
    for d in written:
        case = CaseFile.model_validate_json((tmp_path / f"{d}.json").read_text(encoding="utf-8"))
        assert case.id == str(d)
        assert (tmp_path / f"{d}.solution.json").is_file()

    index = json.loads((tmp_path / "index.json").read_text(encoding="utf-8"))
    assert [c["date"] for c in index["cases"]] == ["2026-12-09", "2026-12-10", "2026-12-11"]
    assert [c["number"] for c in index["cases"]] == [2, 3, 4]
    assert all(set(c) == {"date", "number", "file", "tier"} for c in index["cases"])
    assert index["cases"][0]["file"] == "2026-12-09.json"


def test_published_bytes_match_the_generator_output(tmp_path: Path) -> None:
    publish_days(START, 1, tmp_path, SETTINGS)
    case, solution = build_case(seed_for_date(START), START, SETTINGS)
    on_disk = json.loads((tmp_path / "2026-12-09.json").read_text(encoding="utf-8"))
    assert on_disk == json.loads(case.model_dump_json())
    sol_disk = json.loads((tmp_path / "2026-12-09.solution.json").read_text(encoding="utf-8"))
    assert sol_disk == json.loads(solution.model_dump_json())


def test_second_run_writes_nothing_and_changes_nothing(tmp_path: Path) -> None:
    publish_days(START, 2, tmp_path, SETTINGS)
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    assert publish_days(START, 2, tmp_path, SETTINGS) == []
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before


def test_existing_case_files_are_never_overwritten(tmp_path: Path) -> None:
    existing = tmp_path / "2026-12-09.json"
    existing.write_text(
        json.dumps({"id": "2026-12-09", "number": 99, "difficulty": {"tier": "hard"}}),
        encoding="utf-8",
    )
    written = publish_days(START, 2, tmp_path, SETTINGS)
    assert written == [date(2026, 12, 10)]
    assert json.loads(existing.read_text(encoding="utf-8"))["number"] == 99
    index = json.loads((tmp_path / "index.json").read_text(encoding="utf-8"))
    assert [(c["date"], c["number"], c["tier"]) for c in index["cases"]][0] == (
        "2026-12-09",
        99,
        "hard",
    )


def test_index_ignores_solution_files_and_is_sorted(tmp_path: Path) -> None:
    publish_days(date(2026, 12, 11), 1, tmp_path, SETTINGS)
    publish_days(date(2026, 12, 9), 1, tmp_path, SETTINGS)
    rebuild_index(tmp_path)
    dates = [c["date"] for c in json.loads((tmp_path / "index.json").read_text("utf-8"))["cases"]]
    assert dates == ["2026-12-09", "2026-12-11"]


def test_files_are_utf8_with_real_emoji_not_escapes(tmp_path: Path) -> None:
    publish_days(START, 1, tmp_path, SETTINGS)
    raw = (tmp_path / "2026-12-09.json").read_bytes().decode("utf-8")
    assert "\\ud83" not in raw.lower()


def test_cli_generates_offline_into_the_given_directory(tmp_path: Path) -> None:
    assert main(["--days", "2", "--start", "2026-12-09", "--out", str(tmp_path)]) == 0
    assert (tmp_path / "2026-12-09.json").is_file()
    assert (tmp_path / "2026-12-10.json").is_file()
    assert main(["--days", "2", "--start", "2026-12-09", "--out", str(tmp_path)]) == 0


def test_cli_rejects_non_positive_days(tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        main(["--days", "0", "--out", str(tmp_path)])
