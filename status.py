"""Print the plan usage: the plan, the seven-day window, the five-hour window when the plan has one, and the reading.

Usage: just status       (a reading older than MOONIE_USAGE_CACHE seconds is renewed first, which can take a minute)

`--markdown` gives the short view the skill shows: progress bars, in the language `config.py` sets.

It only reads: it decides nothing and blocks nothing. It always exits 0. This file must stay importable by an older
Python, so that the skill's `python3` can say the version is the problem; reader.py is only imported past that check.
"""

from __future__ import annotations

import os
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from status_text import TEXT  # noqa: E402

MINIMUM_VERSION = (3, 10)
BAR_WIDTH = 15
# Display only: a bar turns yellow, then red, as its window fills.
YELLOW_FROM, RED_FROM = 70, 95
GREEN, YELLOW, RED = "🟢", "🟡", "🔴"
FILL = {GREEN: "🟩", YELLOW: "🟨", RED: "🟥"}
EMPTY = "⬜"
WINDOWS = (("seven_day", "week"), ("five_hour", "session"))


def bar(percent):
    """A progress bar in its level's color, full from 100% up."""
    color = RED if percent >= RED_FROM else YELLOW if percent >= YELLOW_FROM else GREEN
    filled = max(0, min(BAR_WIDTH, round(percent * BAR_WIDTH / 100)))
    return FILL[color] * filled + EMPTY * (BAR_WIDTH - filled)


def number(value, digits, text):
    return f"{value:.{digits}f}".replace(".", text["decimal"])


def moment(stamp, text):
    return f"{datetime.fromtimestamp(stamp):%Y-%m-%d %H:%M} ({text['local']})"


def plan_of(record):
    plan = (record or {}).get("plan")
    return plan if isinstance(plan, str) and plan else None


def report(record, note, now, env):
    if record is None:
        return [f"usage: unknown ({note})"]
    import usage

    lines = usage.describe(record, now, note)
    # usage.py names any string as the plan, an empty one included.
    return lines if plan_of(record) else [line for line in lines if not line.startswith("plan:")]


def markdown_report(record, note, now, env):
    import config
    import usage

    text = TEXT[config.language(env)]
    colon = text["colon"]
    lines = [f"## {text['title']}", ""]
    plan = plan_of(record)
    if plan:
        lines += [f"**{text['plan']}{colon}** {plan}", ""]
    # Diagnostics stay in English, and only appear when something needs a look.
    if record is None or note not in ("cached", "fresh"):
        lines += [note, ""]
    for name, label in WINDOWS:
        window = usage.live_window(record or {}, name, now)
        if window is None:
            if name == "five_hour" and (record is None or record.get("no_five_hour")):
                continue
            lines += [f"**{text[label]}{colon}** {text['unknown']}", ""]
            continue
        percent = window["used_percentage"]
        lines += [
            f"**{text[label]}** {bar(percent)} {number(percent, 0, text)}%  ",
            f"{text['resets']} {moment(window['resets_at'], text)}",
            "",
        ]
    return lines[:-1] if lines[-1] == "" else lines


def main(argv=None, env=None, now=None, version=None, stdout=None, fetch=None):
    stdout = sys.stdout if stdout is None else stdout
    argv = list(sys.argv[1:] if argv is None else argv)
    env = dict(os.environ) if env is None else env
    clock = time.time if now is None else (lambda: now)
    version = tuple(sys.version_info if version is None else version)
    try:
        if version[:2] < MINIMUM_VERSION:
            raise RuntimeError(
                f"it needs Python {MINIMUM_VERSION[0]}.{MINIMUM_VERSION[1]},"
                f" and this is Python {version[0]}.{version[1]}"
            )
        import reader

        record, note = reader.current(env, clock, fetch or reader.fetch)
        view = markdown_report if "--markdown" in argv else report
        lines = view(record, note, clock(), env)
    except Exception as error:
        lines = [f"usage: unknown ({error})".replace("\n", " ")]
    # A word may not fit the console's encoding: a replaced character beats a crash.
    if hasattr(stdout, "reconfigure"):
        stdout.reconfigure(errors="replace")
    stdout.write("\n".join(lines) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
