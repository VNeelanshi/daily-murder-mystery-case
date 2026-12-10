from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import date, timedelta
from pathlib import Path

from pydantic import BaseModel

from .generate import build_case, seed_for_date
from .llm import LLMClient
from .settings import Setting


def _write_json(path: Path, model: BaseModel | dict) -> None:
    data = model.model_dump(mode="json") if isinstance(model, BaseModel) else model
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    path.write_bytes(text.encode("utf-8"))  # bytes, so Windows does not rewrite newlines


def publish_days(
    start: date,
    days: int,
    out_dir: Path,
    settings: Sequence[Setting],
    llm: LLMClient | None = None,
) -> list[date]:
    """Write case + solution files for dates in [start, start+days) that do not exist yet,
    then rebuild index.json. Returns the dates written."""
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[date] = []
    for offset in range(days):
        day = start + timedelta(days=offset)
        case_path = out_dir / f"{day.isoformat()}.json"
        if case_path.exists():
            continue
        case, solution = build_case(seed_for_date(day), day, settings, llm)
        _write_json(out_dir / f"{day.isoformat()}.solution.json", solution)
        _write_json(case_path, case)  # case last: its presence marks the day as done
        written.append(day)
    rebuild_index(out_dir)
    return written


def rebuild_index(out_dir: Path) -> None:
    entries = []
    for path in sorted(out_dir.glob("*.json")):
        if path.name == "index.json" or path.name.endswith(".solution.json"):
            continue
        case = json.loads(path.read_text(encoding="utf-8"))
        entries.append(
            {
                "date": path.stem,
                "number": case["number"],
                "file": path.name,
                "tier": case["difficulty"]["tier"],
            }
        )
    _write_json(out_dir / "index.json", {"cases": entries})
