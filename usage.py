"""The usage report: turn the `/usage` stream of the claude CLI into a record, cache it, and describe it.

The reading comes from Claude Code's own `/usage` command, run by reader.py as `claude -p /usage --output-format
stream-json`: a local command, so no model request and no token spent. Its `usage_report` is the structured copy of
the report that Anthropic documents for the Agent SDK (`SDKUsageReport`). A reading younger than MOONIE_USAGE_CACHE
seconds (60) is reused from the usage file. A window whose reset time has passed counts as unknown.

Parsing is strict: a stream or a report of an unexpected shape fails with its reason, never with a wrong number.
"""

from __future__ import annotations

import json
import math
import os
import re
import sys
import tempfile
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

# Self-contained: the only import outside the standard library is this folder's own platform_dirs.py.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from platform_dirs import user_cache_dir

WINDOWS = ("five_hour", "seven_day")
# The report's meter kinds, as the server names them; rows are classified on `kind` only, never on a label.
KINDS = {"session": "five_hour", "weekly_all": "seven_day"}
SCOPED = "weekly_scoped"
# A scoped row names what it is for: a model or a surface, with the server's display label.
SCOPES = ("model", "surface")
DEFAULTS = {"MOONIE_USAGE_CACHE": 60.0}
# The CLI answers /usage in a few seconds; a cold start from a network share takes longer.
TIMEOUT_S = 60
# A display name longer than this is not one.
MAX_NAME_LENGTH = 64
# A percent above this, or a reset time further ahead than this, is not a reading but a fault (a unit mix-up, a
# corrupted cache): the row is shown as unknown, with the reason, and the other rows stay.
# The reset-time bound is the last day every OS can show in local time (Windows stops at the year 3000); a reset time
# in milliseconds lies far past it.
MAX_PERCENT = 10_000.0
MAX_RESET_EPOCH = int(datetime(3000, 12, 30, tzinfo=timezone.utc).timestamp())
# Digits after the decimal point of a currency's minor unit: the report gives amounts in minor units (cents for USD).
# A currency missing here shows its amounts as unknown rather than as a guess.
MINOR_DIGITS = {
    **dict.fromkeys(("USD", "EUR", "GBP", "CAD", "AUD", "NZD", "CHF", "SEK", "NOK", "DKK", "PLN", "BRL"), 2),
    **dict.fromkeys(("MXN", "INR", "SGD", "HKD", "CNY", "TWD", "UAH", "CZK", "ZAR", "ILS", "TRY"), 2),
    **dict.fromkeys(("JPY", "KRW", "VND"), 0),
}
NO_REPORT = (
    "the /usage answer carried no usage report: it needs a claude.ai login that shows the plan"
    " (not an API key, a setup-token or usage-based billing)"
)
SOURCES = {"cli": "claude /usage", "statusline": "the status line"}


class ShapeError(RuntimeError):
    """The stream or the report is not the documented shape."""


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


# ---------------------------------------------------------------------- the stream


def parse_stream(text: str) -> dict:
    """{"report": usage_report, "cost": total_cost_usd or None} of the CLI's stream-json output, or RuntimeError."""
    report, cost, found = None, None, False
    # One JSON object per "\n": str.splitlines() would also break inside a string holding a raw U+2028, U+2029 or
    # U+0085, which JSON allows unescaped.
    for number, line in enumerate(text.split("\n"), 1):
        line = line.removesuffix("\r")
        if not line.strip():
            continue
        try:
            message = json.loads(line)
        except ValueError as error:
            raise ShapeError(f"line {number} of the /usage stream is not JSON") from error
        if not isinstance(message, dict):
            raise ShapeError(f"line {number} of the /usage stream is not an object")
        if message.get("type") == "assistant" and message.get("usage_report") is not None:
            if found:
                raise ShapeError("the /usage stream carries two usage reports")
            report, found = message["usage_report"], True
        elif message.get("type") == "result":
            if message.get("is_error") is True:
                detail = message.get("result") if isinstance(message.get("result"), str) else message.get("subtype")
                raise RuntimeError(f"/usage ended with an error: {clean(detail)[:200]}")
            cost = message.get("total_cost_usd")
    if not found:
        raise RuntimeError(NO_REPORT)
    return {"report": report, "cost": cost}


# ---------------------------------------------------------------------- the report


# An ISO 8601 date and time, split so that it can be rewritten in the one form Python 3.10's fromisoformat() reads:
# fractional seconds in 6 digits, the offset as +HH:MM. A fraction is only taken after the seconds: one after the
# minutes or the hours ("14:00.5Z") is refused, since Python versions read it differently.
ISO_TIME = re.compile(
    r"([0-9]{4}-[0-9]{2}-[0-9]{2})[Tt ]([0-9]{2}:[0-9]{2}(?::[0-9]{2})?)"
    r"(?:(?<=[0-9]{2}:[0-9]{2}:[0-9]{2})[.,]([0-9]+))?"
    r"([Zz]|[+-][0-9]{2}(?::?[0-9]{2})?)?\Z"
)


def epoch(value: object) -> int | None:
    """An ISO 8601 time as Unix seconds; None for null; ShapeError for anything else."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ShapeError("a resets_at is not a time")
    match = ISO_TIME.match(value)
    if match is None:
        raise ShapeError(f"a resets_at is not an ISO 8601 time: {clean(value)[:40]}")
    day, time_of_day, fraction, offset = match.groups()
    if offset is None:
        raise ShapeError(f"a resets_at has no time zone: {clean(value)[:40]}")
    if offset in ("Z", "z"):
        offset = "+00:00"
    else:
        digits = offset[1:].replace(":", "")
        offset = f"{offset[0]}{digits[:2]}:{digits[2:] or '00'}"
    text = f"{day}T{time_of_day}" + (f".{(fraction + '000000')[:6]}" if fraction else "") + offset
    try:
        stamp = datetime.fromisoformat(text)
    except ValueError as error:
        raise ShapeError(f"a resets_at is not an ISO 8601 time: {clean(value)[:40]}") from error
    return int(stamp.timestamp())


def percent_of(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value) or value < 0:
        raise ShapeError("a percent is not a number from 0 up")
    # + 0.0 turns -0.0 into 0.0, which no view then prints as "-0%".
    return float(value) + 0.0


def implausible(window: dict, now: float) -> str | None:
    """Why a well-formed window cannot be a reading (a percent or a reset time far out of range), or None."""
    if window["used_percentage"] > MAX_PERCENT:
        return "percent out of range"
    resets = window["resets_at"]
    if resets is not None and resets > MAX_RESET_EPOCH:
        return "reset time out of range"
    return None


def clean(text: object) -> str:
    """A name from the server or a cache on one line: control, format and line-separator characters become spaces,
    and runs of spaces one."""
    kept = "".join(" " if unicodedata.category(char) in ("Cc", "Cf", "Zl", "Zp") else char for char in str(text))
    return " ".join(kept.split())


def unnamed(text: object) -> str:
    """A placeholder for a name that cleans to nothing (only invisible characters): its escaped form."""
    return ascii(str(text))[:MAX_NAME_LENGTH] if str(text) else "unnamed"


def scope_name(scope: object) -> tuple[str, str]:
    """(model or surface, display name) of a scoped row."""
    if isinstance(scope, dict):
        for kind in SCOPES:
            named = scope.get(kind)
            name = named.get("display_name") if isinstance(named, dict) else None
            name = clean(name) if isinstance(name, str) else ""
            if 0 < len(name) <= MAX_NAME_LENGTH:
                return kind, name
    raise ShapeError("a weekly_scoped row names no model or surface")


def extra_usage_of(value: object) -> dict | None:
    """The usage-credits block, kept only when enabled; ShapeError when malformed."""
    if value is None:
        return None
    if not isinstance(value, dict) or not isinstance(value.get("is_enabled"), bool):
        raise ShapeError("extra_usage is not the documented shape")
    if not value["is_enabled"]:
        return None
    amounts = {}
    for key in ("used_credits", "monthly_limit"):
        found = value.get(key)
        if found is not None and (
            isinstance(found, bool) or not isinstance(found, int | float) or not math.isfinite(found) or found < 0
        ):
            raise ShapeError(f"extra_usage.{key} is not an amount")
        amounts[key] = found
    currency = value.get("currency")
    if currency is not None and not isinstance(currency, str):
        raise ShapeError("extra_usage.currency is not a code")
    return {**amounts, "currency": currency}


def record_from_report(report: object, now: float) -> dict:
    """The usage record of a /usage report, or RuntimeError with the reason it cannot be one.

    rows: every known row, in the server's order (which the documentation says to keep);
    five_hour, seven_day: the two plan-wide windows, for the plain view and the status line;
    no_five_hour: the plan has a weekly row and no session row at all;
    ignored_kinds: kinds this version does not know and cannot label, so it leaves them out;
    rejected: rows shown as unknown, each with the reason (a percent or a reset time far out of range).
    """
    if not isinstance(report, dict) or "rate_limits" not in report:
        raise ShapeError("the usage report has no rate_limits")
    limits_block = report["rate_limits"]
    if limits_block is None:
        raise RuntimeError("the plan usage could not be read (rate_limits is null): check the claude.ai login")
    if not isinstance(limits_block, dict) or "limits" not in limits_block:
        raise ShapeError("rate_limits is not the documented shape")
    limits = limits_block["limits"]
    if limits is None:
        raise RuntimeError("Claude Code had no usage rows to report (limits is null)")
    if not isinstance(limits, list):
        raise ShapeError("rate_limits.limits is not a list")
    record: dict = {**dict.fromkeys(WINDOWS), "rows": [], "ignored_kinds": [], "rejected": []}
    for row in limits:
        if not isinstance(row, dict) or not isinstance(row.get("kind"), str):
            raise ShapeError("a usage row is not the documented shape")
        kind = row["kind"]
        if kind not in KINDS and kind != SCOPED:
            name = clean(kind)[:MAX_NAME_LENGTH] or unnamed(kind)
            if name not in record["ignored_kinds"]:
                record["ignored_kinds"].append(name)
            continue
        window = {"used_percentage": percent_of(row.get("percent")), "resets_at": epoch(row.get("resets_at"))}
        label = kind
        scope = scope_name(row.get("scope")) if kind == SCOPED else None
        if scope is not None:
            label = f"{kind} ({scope[1]})"
        reason = implausible(window, now)
        if reason is not None:
            record["rejected"].append(f"{label}: {reason}")
            window = {"used_percentage": None, "resets_at": None}
        entry = {"kind": kind, **window}
        if scope is not None:
            entry["scope"], entry["name"] = scope
        else:
            if record[KINDS[kind]] is not None:
                raise ShapeError(f"the report has two {kind} rows")
            record[KINDS[kind]] = window
        record["rows"].append(entry)
    if not record["rows"]:
        raise RuntimeError("the /usage report holds no usage row this version knows")
    record["no_five_hour"] = record["seven_day"] is not None and record["five_hour"] is None
    record["extra_usage"] = extra_usage_of(limits_block.get("extra_usage"))
    record["source"] = "cli"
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


def young(record: dict | None, now: float, env: dict[str, str]) -> bool:
    """Whether a reading was written less than MOONIE_USAGE_CACHE seconds ago."""
    written = record.get("written_at") if record else None
    if isinstance(written, bool) or not isinstance(written, int | float):
        return False
    return 0 <= now - written <= levels(env)["MOONIE_USAGE_CACHE"]


def cost_note(cost: object) -> str:
    """The note of a fresh reading: "fresh", or what is odd about its cost, which should be 0 (a local command). The
    server's value is never quoted whole: a number is shown in at most 6 significant digits."""
    if cost is None:
        return "fresh"
    if isinstance(cost, bool) or not isinstance(cost, int | float):
        return "fresh, but the reading's cost is not a number (expected 0)"
    try:
        value = float(cost)
    except OverflowError:
        value = math.inf
    if not math.isfinite(value):
        return "fresh, but the reading's cost is not a number (expected 0)"
    if value == 0:
        return "fresh"
    return f"fresh, but the reading cost {value:g} USD (expected 0)"


def reading(env: dict[str, str], clock, fetch) -> tuple[dict | None, str]:
    """(record, note): a cached reading younger than the cache window, else a fresh one.

    A fresh reading is dated when the CLI's answer came back, not when it was asked for. One that cannot be stored
    (a full or read-only disk) is still given, with a note.
    """
    path = usage_file(env)
    cached = read(path)
    if young(cached, clock(), env):
        return cached, "cached"
    try:
        answer = fetch(path.parent)
        record = record_from_report(answer["report"], clock())
    except RuntimeError as error:
        return None, str(error)
    note = cost_note(answer.get("cost"))
    try:
        write_atomic(path, record)
    except OSError as error:
        note += f", but it could not be stored ({error.strerror or type(error).__name__})"
    return record, note


# ---------------------------------------------------------------------------- state


def live(value: object, now: float) -> dict | None:
    """A window still running: a percent in range, and a reset time in the future (up to MAX_RESET_EPOCH) or none
    given. Checked again here because a cache file may hold anything (NaN, Infinity, a reset time in milliseconds)."""
    if not isinstance(value, dict):
        return None
    percent = value.get("used_percentage")
    if isinstance(percent, bool) or not isinstance(percent, int | float) or not math.isfinite(percent):
        return None
    if not 0 <= percent <= MAX_PERCENT:
        return None
    resets = value.get("resets_at")
    if resets is not None and (isinstance(resets, bool) or not isinstance(resets, int)):
        return None
    if resets is not None and not now < resets <= MAX_RESET_EPOCH:
        return None
    return {**value, "used_percentage": float(percent) + 0.0}


def live_window(record: dict, name: str, now: float) -> dict | None:
    return live(record.get(name), now)


def scoped_rows(record: dict | None) -> list[dict]:
    rows = (record or {}).get("rows")
    if not isinstance(rows, list):
        return []
    return [row for row in rows if isinstance(row, dict) and row.get("kind") == SCOPED]


def amount(value: object, currency: object) -> str | None:
    """An amount in minor units as text in its currency, or None when it cannot be said for sure."""
    digits = MINOR_DIGITS.get(currency) if isinstance(currency, str) else None
    if digits is None or isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return f"{value / 10**digits:.{digits}f}"


def extra_text(extra: dict, unknown: str, no_cap: str, decimal: str = ".") -> str:
    """`12.34 / 50.00 USD`, `12.34 USD (no cap of its own)`, or unknown."""
    used = amount(extra.get("used_credits"), extra.get("currency"))
    if used is None:
        return unknown
    currency = extra["currency"]
    if extra.get("monthly_limit") is None:
        return f"{used.replace('.', decimal)} {currency} ({no_cap})"
    cap = amount(extra["monthly_limit"], currency)
    return f"{used.replace('.', decimal)} / {cap.replace('.', decimal)} {currency}" if cap is not None else unknown


def window_text(value: dict) -> str:
    if value.get("resets_at") is None:
        return f"{value['used_percentage']:.0f}%, no reset time given"
    reset = datetime.fromtimestamp(value["resets_at"]).strftime("%Y-%m-%d %H:%M")
    return f"{value['used_percentage']:.0f}%, resets {reset} (local time)"


def age(record: dict, now: float) -> float:
    """Seconds since a reading was written; never negative, even for a reading dated in the future."""
    written = record.get("written_at")
    if isinstance(written, bool) or not isinstance(written, int | float):
        return 0.0
    return max(0.0, now - written)


def describe(record: dict | None, now: float, note: str) -> list[str]:
    record = record or {}
    lines = []
    for name, label in zip(WINDOWS, ("five-hour", "seven-day"), strict=True):
        value = live_window(record, name, now)
        if value is None:
            no_window = name == "five_hour" and record.get("no_five_hour")
            lines.append(f"{label}: none on this plan" if no_window else f"{label}: unknown")
            continue
        lines.append(f"{label}: {window_text(value)}")
    for row in scoped_rows(record):
        value = live(row, now)
        lines.append(f"seven-day ({clean(row.get('name'))}): {window_text(value) if value else 'unknown'}")
    extra = record.get("extra_usage")
    if isinstance(extra, dict):
        lines.append(f"extra usage: {extra_text(extra, 'unknown', 'no cap of its own')}")
    ignored = record.get("ignored_kinds")
    if isinstance(ignored, list) and ignored:
        names = ", ".join(clean(name) or unnamed(name) for name in ignored)
        lines.append(f"ignored: limit kinds this version does not know ({names})")
    rejected = record.get("rejected")
    if isinstance(rejected, list) and rejected:
        lines.append(f"shown as unknown: {'; '.join(map(clean, rejected))}")
    if record:
        source = SOURCES.get(record.get("source"), SOURCES["cli"])
        lines.append(f"reading: {note}, {age(record, now):.0f} s old, from {source}")
    return lines
