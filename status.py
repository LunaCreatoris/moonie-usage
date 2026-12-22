"""Print the plan usage: every limit row (five-hour, weekly, model-scoped), extra usage when on, and the reading.

Usage: just status       (a reading older than MOONIE_USAGE_CACHE seconds is renewed first: usually a few
                         seconds, never past reader.py's BUDGET_S, just under two minutes)

`--markdown` gives the short view the skill shows: progress bars, in the language `config.py` sets.

It only reads: it decides nothing and blocks nothing. It exits 0, except when stopped by Ctrl-C or a stop signal,
which end it as they would end any program. This file must stay importable by an older Python, so that the skill's
`python3` can say the version is the problem; reader.py is only imported past that check.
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


def bar(percent):
    """A progress bar in its level's color, full from 100% up."""
    color = RED if percent >= RED_FROM else YELLOW if percent >= YELLOW_FROM else GREEN
    filled = max(0, min(BAR_WIDTH, round(percent * BAR_WIDTH / 100)))
    return FILL[color] * filled + EMPTY * (BAR_WIDTH - filled)


def number(value, digits, text):
    return f"{value:.{digits}f}".replace(".", text["decimal"])


def moment(stamp, text):
    return f"{datetime.fromtimestamp(stamp):%Y-%m-%d %H:%M} ({text['local']})"


def rows_of(record):
    """The record's rows in the server's order; a record without them (an older cache) has its two windows."""
    rows = (record or {}).get("rows")
    if isinstance(rows, list):
        return [row for row in rows if isinstance(row, dict)]
    found = []
    for name, kind in (("five_hour", "session"), ("seven_day", "weekly_all")):
        if isinstance((record or {}).get(name), dict):
            found.append({"kind": kind, **record[name]})
    return found


# Characters that mean something inside a markdown line, escaped in any name from the server or a cache. A name
# never starts a line, so the line-start marks (#, -, +, digits and a dot) need no escape. An underscore inside a
# word (monthly_all) emphasises nothing, so it stays as it is. An ampersand would start an entity ("&amp;" shows as
# "&"), so it is escaped too.
MARKDOWN = "\\`*[]<>|~&"


def escape(value):
    """A name on one line, with its markdown characters escaped, so that it shows as itself."""
    import usage

    text = usage.clean(value)
    found = []
    for index, char in enumerate(text):
        inside_word = 0 < index < len(text) - 1 and text[index - 1].isalnum() and text[index + 1].isalnum()
        found.append(f"\\{char}" if char in MARKDOWN or (char == "_" and not inside_word) else char)
    return "".join(found)


def label_of(row, text):
    if row.get("kind") == "session":
        return text["session"]
    if row.get("kind") == "weekly_scoped":
        return f"{text['week']} ({escape(row.get('name'))})"
    return text["week"]


def report(record, note, now, env):
    import usage

    # A note may quote the server (a reset time, an error's text): on one line.
    note = usage.clean(note)
    if record is None:
        return [f"usage: unknown ({note})"]
    return usage.describe(record, now, note)


def markdown_report(record, note, now, env):
    import config
    import usage

    text = TEXT[config.language(env)]
    colon = text["colon"]
    lines = [f"## {text['title']}", ""]
    # Diagnostics stay in English, and only appear when something needs a look.
    # A note may quote the server (a reset time, an error's text): on one line and escaped, like a name.
    if record is None or note not in ("cached", "fresh"):
        lines += [escape(note), ""]
    ignored = (record or {}).get("ignored_kinds")
    if isinstance(ignored, list) and ignored:
        names = ", ".join(escape(name) or escape(usage.unnamed(name)) for name in ignored)
        lines += [f"limit kinds this version does not know, left out: {names}", ""]
    rejected = (record or {}).get("rejected")
    if isinstance(rejected, list) and rejected:
        lines += [f"shown as unknown: {'; '.join(map(escape, rejected))}", ""]
    rows = rows_of(record)
    if not rows:
        lines += [f"**{text['week']}{colon}** {text['unknown']}", ""]
    for row in rows:
        label = label_of(row, text)
        window = usage.live(row, now)
        if window is None:
            lines += [f"**{label}{colon}** {text['unknown']}", ""]
            continue
        percent = window["used_percentage"]
        head = f"**{label}** {bar(percent)} {number(percent, 0, text)}%"
        if window.get("resets_at") is None:
            lines += [head, ""]
            continue
        lines += [f"{head}  ", f"{text['resets']} {moment(window['resets_at'], text)}", ""]
    extra = (record or {}).get("extra_usage")
    if isinstance(extra, dict):
        amounts = usage.extra_text(extra, text["unknown"], text["no_cap"], text["decimal"])
        lines += [f"**{text['extra']}{colon}** {amounts}", ""]
    if record is not None:
        source = text["statusline"] if record.get("source") == "statusline" else "/usage"
        lines += [f"*{text['source']}{colon} {source}*", ""]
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

        record, note = reader.current(env, clock, fetch)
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
