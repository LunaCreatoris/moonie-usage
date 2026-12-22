"""The usage report: turn a /usage answer into a record, cache it, and describe it.

The reading comes from the Agent SDK's /usage command, run by `sdk/read_usage.mjs` (see reader.py): a local command, so
no model request and no token spent. A reading younger than MOONIE_USAGE_CACHE seconds (60) is reused from the usage
file.
A window whose reset time has passed counts as unknown.

Personal use only: this runs the official Agent SDK on the user's own login, and is not offered to anyone else (see the
README).
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

# Self-contained: the only import outside the standard library is this folder's own platform_dirs.py.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from platform_dirs import user_cache_dir

WINDOWS = ("five_hour", "seven_day")
# The report's meter kinds, as the server names them; rows are classified on `kind` only.
KINDS = {"session": "five_hour", "weekly_all": "seven_day"}
DEFAULTS = {"MOONIE_USAGE_CACHE": 60.0}
# The first reading after an install starts the SDK cold, which can take over a minute from a network share.
TIMEOUT_S = 180
# A plan name longer than this is not one.
MAX_PLAN_LENGTH = 64


def levels(env: dict[str, str]) -> dict[str, float]:
    found = {}
    for key, default in DEFAULTS.items():
        try:
            found[key] = float(env.get(key, default))
        except ValueError:
            found[key] = default
    return found


def usage_file(env: dict[str, str]) -> Path:
    if env.get("MOONIE_USAGE_FILE"):
        return Path(env["MOONIE_USAGE_FILE"])
    return user_cache_dir(env=env) / "moonie-usage" / "usage.json"


# ---------------------------------------------------------------------- the report


def epoch(value: object) -> int | None:
    """An ISO 8601 time as Unix seconds, or None."""
    if not isinstance(value, str):
        return None
    try:
        return int(datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp())
    except ValueError:
        return None


def record_from_report(report: object, now: float) -> dict:
    """The usage record of a /usage report: each window, or None when it is missing or malformed."""
    record: dict = dict.fromkeys(WINDOWS)
    limits = (report.get("rate_limits") or {}).get("limits") if isinstance(report, dict) else None
    for row in limits if isinstance(limits, list) else []:
        if not isinstance(row, dict) or row.get("kind") not in KINDS:
            continue
        percent, resets = row.get("percent"), epoch(row.get("resets_at"))
        if isinstance(percent, int | float) and not isinstance(percent, bool) and resets is not None:
            record[KINDS[row["kind"]]] = {"used_percentage": float(percent), "resets_at": resets}
    # Some plans have no five-hour window: a good weekly row and no session row at all, unlike a malformed one.
    kinds = {row.get("kind") for row in limits if isinstance(row, dict)} if isinstance(limits, list) else set()
    record["no_five_hour"] = record["seven_day"] is not None and "session" not in kinds
    record["written_at"] = int(now)
    return record


# ------------------------------------------------------------------ reading, cache


def read(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def write_atomic(path: Path, record: dict) -> None:
    """Write the reading through a temporary file renamed over it, so a reader never sees half of it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(prefix=".usage-", suffix=".json", dir=path.parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(record, stream)
            stream.write("\n")
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def reading(env: dict[str, str], now: float, fetch) -> tuple[dict | None, str]:
    """(record, note): a cached reading younger than the cache window, else a fresh one."""
    path = usage_file(env)
    cached = read(path)
    written = cached.get("written_at") if cached else None
    if isinstance(written, int | float) and 0 <= now - written <= levels(env)["MOONIE_USAGE_CACHE"]:
        return cached, "cached"
    try:
        answer = fetch(path.parent)
    except RuntimeError as error:
        return None, str(error)
    record = record_from_report(answer["report"], now)
    # The report says nothing about the plan, which can happen for one reading: the last good reading stays.
    if record["five_hour"] is None and record["seven_day"] is None:
        return None, "the /usage answer had no usable window"
    plan = answer.get("plan")
    record["plan"] = plan if isinstance(plan, str) and 0 < len(plan) <= MAX_PLAN_LENGTH else None
    write_atomic(path, record)
    cost = answer.get("cost")
    note = "fresh" if cost in (0, None) else f"fresh, but the reading cost {cost} USD (expected 0)"
    return record, note


# ---------------------------------------------------------------------------- state


def live_window(record: dict, name: str, now: float) -> dict | None:
    value = record.get(name)
    if not isinstance(value, dict):
        return None
    if not isinstance(value.get("used_percentage"), int | float) or not isinstance(value.get("resets_at"), int):
        return None
    return value if value["resets_at"] > now else None


def describe(record: dict | None, now: float, note: str) -> list[str]:
    lines = []
    if record and isinstance(record.get("plan"), str):
        lines.append(f"plan: {record['plan']}")
    for name, label in zip(WINDOWS, ("five-hour", "seven-day"), strict=True):
        value = live_window(record or {}, name, now)
        if value is None:
            no_window = name == "five_hour" and (record or {}).get("no_five_hour")
            lines.append(f"{label}: none on this plan" if no_window else f"{label}: unknown")
            continue
        reset = datetime.fromtimestamp(value["resets_at"]).strftime("%Y-%m-%d %H:%M")
        lines.append(f"{label}: {value['used_percentage']:.0f}%, resets {reset} (local time)")
    if record:
        lines.append(f"reading: {note}, {now - record['written_at']:.0f} s old")
    return lines
