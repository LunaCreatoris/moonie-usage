"""statusline.py: the optional status line whose rate_limits are the reading's fallback, never a source of its own."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import NOW

import reader
import status
import statusline

HERE = Path(__file__).resolve().parents[1]
FIVE_HOUR_RESET = int(NOW + 2 * 3600)
WEEKLY_RESET = int(NOW + 3 * 24 * 3600)


def payload(five_hour=23.5, seven_day=41.2, **extra):
    limits = {}
    if five_hour is not None:
        limits["five_hour"] = {"used_percentage": five_hour, "resets_at": FIVE_HOUR_RESET}
    if seven_day is not None:
        limits["seven_day"] = {"used_percentage": seven_day, "resets_at": WEEKLY_RESET}
    other = {"model": {"display_name": "Model A"}, "workspace": {"current_dir": "somewhere"}}
    return {**other, "rate_limits": limits, **extra}


def feed(env, data, now=NOW, version=None):
    out = io.StringIO()
    text = data if isinstance(data, str) else json.dumps(data)
    assert statusline.main(io.StringIO(text), out, env, now, version) == 0
    return out.getvalue()


def test_both_windows_are_written_with_their_time_and_printed(env):
    assert feed(env, payload()) == "5h 24% · 7d 41%\n"
    record = reader.usage.read(reader.statusline_path(env))
    assert record == {
        "rows": [
            {"kind": "session", "used_percentage": 23.5, "resets_at": FIVE_HOUR_RESET},
            {"kind": "weekly_all", "used_percentage": 41.2, "resets_at": WEEKLY_RESET},
        ],
        "source": "statusline",
        "written_at": int(NOW),
        "five_hour": {"used_percentage": 23.5, "resets_at": FIVE_HOUR_RESET},
        "seven_day": {"used_percentage": 41.2, "resets_at": WEEKLY_RESET},
    }


def test_only_rate_limits_are_kept_from_the_input(env):
    feed(env, payload())
    text = reader.statusline_path(env).read_text(encoding="utf-8")
    assert "Model A" not in text and "somewhere" not in text


def test_a_missing_window_is_left_out(env):
    assert feed(env, payload(five_hour=None)) == "7d 41%\n"
    record = reader.usage.read(reader.statusline_path(env))
    assert record["five_hour"] is None and [row["kind"] for row in record["rows"]] == ["weekly_all"]


@pytest.mark.parametrize(
    "data",
    [
        {"model": {}},
        {"rate_limits": None},
        {"rate_limits": {}},
        payload(five_hour=None, seven_day=None),
        "not json",
        "",
        "[]",
    ],
)
def test_no_window_writes_nothing_and_says_so(env, data):
    assert feed(env, data) == "usage: no rate limits in this session yet\n"
    assert not reader.statusline_path(env).exists()


@pytest.mark.parametrize(
    "window",
    [
        {"used_percentage": "41", "resets_at": WEEKLY_RESET},
        {"used_percentage": True, "resets_at": WEEKLY_RESET},
        {"used_percentage": -3, "resets_at": WEEKLY_RESET},
        {"used_percentage": 41},
        {"used_percentage": 41, "resets_at": "tomorrow"},
        {"used_percentage": 41, "resets_at": 0},
        {"used_percentage": float("nan"), "resets_at": WEEKLY_RESET},
        [41],
    ],
)
def test_a_malformed_window_is_dropped_rather_than_guessed(env, window):
    data = {"rate_limits": {"seven_day": window}}
    assert feed(env, data) == "usage: no rate limits in this session yet\n"


def test_an_old_python_prints_unknown_and_writes_nothing(env):
    assert feed(env, payload(), version=(3, 9)) == "usage: unknown (it needs Python 3.10)\n"
    assert not reader.statusline_path(env).exists()


def test_a_status_line_reading_is_the_usage_view_fallback_when_the_cli_fails(env):
    # A fallback only: the CLI runs first, and its failure brings the status-line figures, said to come from there.
    feed(env, payload())
    calls = []

    def failing(folder):
        calls.append(folder)
        raise RuntimeError("`claude` is not on the PATH")

    out = io.StringIO()
    status.main(["--markdown"], env=env, now=NOW + 5, stdout=out, fetch=failing)
    lines = out.getvalue().splitlines()
    assert calls, "the CLI must run even while the status-line reading is fresh"
    assert lines[2].startswith("last good reading, as this one failed"), lines
    assert lines[4].startswith("**Session** ") and lines[4].endswith(" 24%  "), lines
    assert lines[-1] == "*Source: status line*"
    out = io.StringIO()
    status.main([], env=env, now=NOW + 5, stdout=out, fetch=failing)
    assert out.getvalue().splitlines()[-1].endswith(", 5 s old, from the status line")


def test_a_real_process_reads_stdin_and_exits_zero(env):
    result = subprocess.run(
        [sys.executable, "-B", str(HERE / "statusline.py")],
        input=json.dumps(payload()),
        capture_output=True,
        text=True,
        encoding="utf-8",
        env={**os.environ, **env, "PYTHONIOENCODING": "utf-8"},
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == "5h 24% · 7d 41%\n"
    assert reader.statusline_path(env).is_file()


# ------------------------------------------------------------- breaker: odd status-line inputs


def test_a_reset_time_in_milliseconds_does_not_take_the_views_down(env):
    # Reproduction: resets_at sent in milliseconds (FIVE_HOUR_RESET * 1000) passes window_of() (any positive number),
    # is written, then both views die on datetime.fromtimestamp(): "usage: unknown (year 62011 is out of range)".
    data = {
        "rate_limits": {
            "five_hour": {"used_percentage": 10, "resets_at": FIVE_HOUR_RESET * 1000},
            "seven_day": {"used_percentage": 20, "resets_at": WEEKLY_RESET * 1000},
        }
    }
    feed(env, data)

    def failing(folder):
        raise RuntimeError("no CLI here")

    for argv in (["--markdown"], []):
        out = io.StringIO()
        status.main(argv, env=env, now=NOW + 5, stdout=out, fetch=failing)
        assert not out.getvalue().startswith("usage: unknown"), out.getvalue()


def test_a_negative_zero_percent_is_not_printed_with_a_minus_sign(env):
    # Reproduction: used_percentage -0.0 passes window_of() (-0.0 < 0 is false) and the status line prints "7d -0%".
    assert feed(env, {"rate_limits": {"seven_day": {"used_percentage": -0.0, "resets_at": WEEKLY_RESET}}}) == "7d 0%\n"


def test_a_status_line_that_cannot_store_its_reading_still_shows_it(env, monkeypatch):
    # Repro: the state folder is full or read-only. The write fails, and the line Claude Code shows becomes
    # "usage: unknown (...)" although the input carried both windows.
    def full(path, record):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(reader.usage, "write_atomic", full)
    assert feed(env, payload()) == "5h 24% · 7d 41%\n"


def test_a_reset_time_in_milliseconds_is_named_rather_than_shown(env):
    data = {"rate_limits": {"seven_day": {"used_percentage": 20, "resets_at": WEEKLY_RESET * 1000}}}
    assert feed(env, data) == "usage: unknown (seven_day: reset time out of range)\n"
    record = reader.usage.read(reader.statusline_path(env))
    assert record["seven_day"] is None and record["rejected"] == ["seven_day: reset time out of range"]


@pytest.mark.parametrize("page", ["README.md", "wiki/guide/en/index.md", "wiki/guide/fr/index.md"])
def test_the_documented_status_line_setting_is_json_with_the_path_quoted(page):
    # A clone path with a space ("My Projects") split the unquoted command in two, and the status line ran nothing.
    import re
    import shlex

    text = (HERE / page).read_text(encoding="utf-8")
    (block,) = [found for found in re.findall(r"```json\n(.*?)```", text, re.S) if "statusLine" in found]
    command = json.loads(block)["statusLine"]["command"]
    clone = "Clone With Spaces/moonie usage"
    assert shlex.split(command.replace("<clone>", clone)) == ["python3", f"{clone}/statusline.py"]
