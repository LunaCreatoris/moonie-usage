"""An optional Claude Code status line whose figures are the usage reading's fallback, never a source of its own.

Set it by hand as the `statusLine` command of your Claude Code settings (see the README). Claude Code runs it with
its session data as JSON on stdin; when that data holds `rate_limits.five_hour` or `rate_limits.seven_day`
(`used_percentage` from 0 to 100, `resets_at` in Unix epoch seconds), this writes them to the plugin's state folder
as a status-line reading with its time, and prints a short line such as `5h 23% · 7d 41%`. Each window may be
absent: Claude Code only sends what it has. The view gives that reading only when a `/usage` reading fails and it is
the newer one (reader.current, decision D6).

It never edits a setting, and only reads `rate_limits` from its input. It always exits 0. This file must stay
importable by an older Python, like the status it serves.
"""

from __future__ import annotations

import json
import math
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

MINIMUM_VERSION = (3, 10)
WINDOWS = (("five_hour", "session", "5h"), ("seven_day", "weekly_all", "7d"))


def window_of(value):
    """{"used_percentage", "resets_at"} of a documented window, or None when absent or not that shape."""
    if not isinstance(value, dict):
        return None
    percent, resets = value.get("used_percentage"), value.get("resets_at")
    if isinstance(percent, bool) or not isinstance(percent, (int, float)) or not math.isfinite(percent):
        return None
    if isinstance(resets, bool) or not isinstance(resets, (int, float)) or not math.isfinite(resets):
        return None
    if percent < 0 or resets <= 0:
        return None
    # + 0.0 turns -0.0 into 0.0, which would print as "-0%".
    return {"used_percentage": float(percent) + 0.0, "resets_at": int(resets)}


def record_from_input(data, now):
    """The status-line reading of Claude Code's status-line input, or None when it carries no window.

    A well-formed window far out of range (a reset time in milliseconds, a huge percent) is not kept: it is named in
    `rejected`, and a reading holding only such windows is still written, so the views say why they show unknown.
    """
    # Imported here, past main()'s version check: usage.py needs Python 3.10.
    import usage

    limits = data.get("rate_limits") if isinstance(data, dict) else None
    if not isinstance(limits, dict):
        return None
    record = {"rows": [], "source": "statusline", "written_at": int(now)}
    rejected = []
    for name, kind, _ in WINDOWS:
        window = window_of(limits.get(name))
        reason = usage.implausible(window, now) if window is not None else None
        if reason is not None:
            rejected.append(f"{name}: {reason}")
            window = None
        record[name] = window
        if window is not None:
            record["rows"].append({"kind": kind, **window})
    if rejected:
        record["rejected"] = rejected
    return record if record["rows"] or rejected else None


def line_of(record):
    if record is None:
        return "usage: no rate limits in this session yet"
    if not record["rows"]:
        return f"usage: unknown ({'; '.join(record.get('rejected', []))})"
    parts = [
        f"{short} {record[name]['used_percentage']:.0f}%" for name, _, short in WINDOWS if record.get(name) is not None
    ]
    return " · ".join(parts)


def main(stdin=None, stdout=None, env=None, now=None, version=None):
    stdin = sys.stdin if stdin is None else stdin
    stdout = sys.stdout if stdout is None else stdout
    env = dict(os.environ) if env is None else env
    now = time.time() if now is None else now
    version = tuple(sys.version_info if version is None else version)
    try:
        if version[:2] < MINIMUM_VERSION:
            raise RuntimeError(f"it needs Python {MINIMUM_VERSION[0]}.{MINIMUM_VERSION[1]}")
        try:
            data = json.loads(stdin.read())
        except ValueError:
            data = None
        record = record_from_input(data, now)
        if record is not None:
            import reader

            # A full or read-only state folder must not hide the line: the input already holds it.
            try:
                reader.usage.write_atomic(reader.statusline_path(env), record)
            except OSError:
                pass
        line = line_of(record)
    except Exception as error:
        line = f"usage: unknown ({error})".replace("\n", " ")
    if hasattr(stdout, "reconfigure"):
        stdout.reconfigure(errors="replace")
    stdout.write(line + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
