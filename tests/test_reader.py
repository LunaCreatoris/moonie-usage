"""reader.py: the claude CLI run, the cached reading, the status-line reading, the last good one, one run at a time."""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

import pytest
from conftest import NOW, limit, model_scope, report, stream

import reader

WEEKLY_RESET = int(NOW + 3 * 24 * 3600)
FIVE_HOUR_RESET = int(NOW + 2 * 3600)


def answer(percent=28):
    return {"report": report([limit("weekly_all", percent)]), "cost": 0}


def store(env, written_at, percent=28.0, no_five_hour=True):
    reader.usage.write_atomic(
        reader.usage_path(env),
        {
            "seven_day": {"used_percentage": percent, "resets_at": WEEKLY_RESET},
            "five_hour": None,
            "no_five_hour": no_five_hour,
            "written_at": int(written_at),
        },
    )


def feed(env, written_at, week=41.0, five_hour=None):
    rows = [{"kind": "weekly_all", "used_percentage": week, "resets_at": WEEKLY_RESET}]
    record = {
        "seven_day": {"used_percentage": week, "resets_at": WEEKLY_RESET},
        "five_hour": None,
        "rows": rows,
        "source": "statusline",
        "written_at": int(written_at),
    }
    if five_hour is not None:
        record["five_hour"] = {"used_percentage": five_hour, "resets_at": FIVE_HOUR_RESET}
        rows.insert(0, {"kind": "session", **record["five_hour"]})
    reader.usage.write_atomic(reader.statusline_path(env), record)


def failing(folder):
    raise RuntimeError("`claude` is not on the PATH")


# ----------------------------------------------------------------- cache and fallback


def test_a_young_reading_is_reused_without_running_the_cli(env):
    store(env, NOW - 10)
    record, note = reader.current(env, lambda: NOW, failing)
    assert note == "cached"
    assert record["seven_day"]["used_percentage"] == 28.0


def test_an_old_reading_is_renewed_and_stored(env):
    store(env, NOW - 600)
    calls = []
    record, note = reader.current(env, lambda: NOW, lambda folder: calls.append(folder) or answer(41))
    assert note == "fresh" and len(calls) == 1
    assert record["seven_day"]["used_percentage"] == 41.0
    assert record["source"] == "cli" and "plan" not in record
    assert reader.usage.read(reader.usage_path(env))["seven_day"]["used_percentage"] == 41.0


def test_a_failed_reading_gives_the_last_good_one_with_the_reason(env):
    store(env, NOW - 600, 33.0)
    record, note = reader.current(env, lambda: NOW, failing)
    assert record["seven_day"]["used_percentage"] == 33.0
    assert note == "last good reading, as this one failed: `claude` is not on the PATH"


def test_a_failed_first_reading_says_why(env):
    assert reader.current(env, lambda: NOW, failing) == (None, "`claude` is not on the PATH")


def test_a_report_of_a_wrong_shape_keeps_the_last_good_reading(env):
    store(env, NOW - 600, 33.0)
    bad = {"report": report([limit("weekly_all", "lots")]), "cost": 0}
    record, note = reader.current(env, lambda: NOW, lambda folder: bad)
    assert record["seven_day"]["used_percentage"] == 33.0
    assert note == "last good reading, as this one failed: a percent is not a number from 0 up"
    assert reader.usage.read(reader.usage_path(env))["seven_day"]["used_percentage"] == 33.0


def test_a_reading_that_cost_something_says_so(env):
    record, note = reader.current(env, lambda: NOW, lambda folder: {**answer(), "cost": 0.01})
    assert note == "fresh, but the reading cost 0.01 USD (expected 0)"


def test_the_lock_is_released_after_a_reading_even_a_crashed_one(env):
    def boom(folder):
        raise ValueError("boom")

    with pytest.raises(ValueError):
        reader.current(env, lambda: NOW, boom)
    assert not reader.lock_path(env).exists()
    reader.current(env, lambda: NOW, failing)
    assert not reader.lock_path(env).exists()


def test_a_reading_held_by_another_process_is_waited_for(env):
    store(env, NOW - 600, 10.0)
    lock = reader.lock_path(env)
    lock.mkdir(parents=True)
    pauses = []

    def sleep(seconds):
        # The other process finishes: its reading lands in the cache and its lock goes.
        pauses.append(seconds)
        store(env, NOW, 50.0)
        lock.rmdir()

    record, note = reader.current(env, lambda: NOW, failing, sleep)
    assert pauses == [reader.LOCK_PAUSE_S]
    assert note == "cached" and record["seven_day"]["used_percentage"] == 50.0


def test_a_reading_that_never_ends_gives_the_last_good_one(env):
    store(env, NOW - 600, 12.0)
    reader.lock_path(env).mkdir(parents=True)
    times = iter([NOW, NOW, NOW, NOW + reader.LOCK_STALE_S + 1])
    record, note = reader.current(env, lambda: next(times), failing, lambda seconds: None)
    assert record["seven_day"]["used_percentage"] == 12.0
    assert note == "last good reading, as another reading is still running"


def test_a_reading_that_never_ends_with_nothing_stored_says_so(env):
    reader.lock_path(env).mkdir(parents=True)
    times = iter([NOW, NOW, NOW, NOW + reader.LOCK_STALE_S + 1])
    assert reader.current(env, lambda: next(times), failing, lambda seconds: None) == (None, "no reading yet")


def test_a_lock_left_by_a_killed_process_is_taken_over(env):
    lock = reader.lock_path(env)
    lock.mkdir(parents=True)
    old = time.time() - reader.LOCK_STALE_S - 60
    os.utime(lock, (old, old))
    record, note = reader.current(env, lambda: NOW, lambda folder: answer(9))
    assert note == "fresh" and record["seven_day"]["used_percentage"] == 9.0


# ------------------------------------------------------------------ status-line reading


def test_a_young_status_line_reading_is_used_instead_of_the_cli(env):
    store(env, NOW - 600)
    feed(env, NOW - 5, 41.0)
    record, note = reader.current(env, lambda: NOW, failing)
    assert note == "cached"
    assert record["source"] == "statusline" and record["seven_day"]["used_percentage"] == 41.0
    # The last /usage reading said the plan has no five-hour window.
    assert record["no_five_hour"] is True


def test_an_old_status_line_reading_is_not_used(env):
    feed(env, NOW - 600, 41.0, five_hour=20.0)
    record, note = reader.current(env, lambda: NOW, lambda folder: answer(30))
    assert note == "fresh" and record["seven_day"]["used_percentage"] == 30.0


def test_a_status_line_reading_without_the_five_hours_needs_the_cli_unless_the_plan_has_none(env):
    feed(env, NOW - 5, 41.0)
    # No /usage reading yet: nothing says the plan lacks a five-hour window.
    record, note = reader.current(env, lambda: NOW, lambda folder: answer(30))
    assert note == "fresh"
    store(env, NOW - 600, no_five_hour=False)
    record, note = reader.current(env, lambda: NOW, lambda folder: answer(31))
    assert note == "fresh" and record["seven_day"]["used_percentage"] == 31.0


def test_a_status_line_reading_with_both_windows_covers_any_plan(env):
    feed(env, NOW - 5, 41.0, five_hour=20.0)
    record, note = reader.current(env, lambda: NOW, failing)
    assert note == "cached" and record["five_hour"]["used_percentage"] == 20.0
    assert record["no_five_hour"] is False


def test_a_young_cli_reading_wins_over_a_status_line_reading(env):
    store(env, NOW - 10, 28.0)
    feed(env, NOW - 5, 41.0)
    record, note = reader.current(env, lambda: NOW, failing)
    assert note == "cached" and record["seven_day"]["used_percentage"] == 28.0


def test_a_failed_reading_falls_back_to_the_newest_good_one(env):
    store(env, NOW - 900, 28.0)
    feed(env, NOW - 300, 41.0, five_hour=20.0)
    record, note = reader.current(env, lambda: NOW, failing)
    assert record["source"] == "statusline" and note.startswith("last good reading, as this one failed")


@pytest.mark.parametrize("content", ["not json", "[]", '{"written_at": "soon"}', '{"written_at": true}'])
def test_a_broken_status_line_file_is_ignored(env, content):
    path = reader.statusline_path(env)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    record, note = reader.current(env, lambda: NOW, lambda folder: answer(30))
    assert note == "fresh"


# ---------------------------------------------------------------------------- folders


def test_the_state_folder_is_per_configuration_folder(env, tmp_path):
    other = {**env, "CLAUDE_CONFIG_DIR": str(tmp_path / "other")}
    assert reader.state_dir(env) != reader.state_dir(other)
    assert reader.state_dir(env).parent == Path(env["MOONIE_USAGE_STATE_DIR"])


def test_the_default_state_folder_is_moonie_usage_in_the_user_cache(env, tmp_path, monkeypatch):
    monkeypatch.setattr(reader, "user_cache_dir", lambda env: tmp_path / "cache")
    default = {key: value for key, value in env.items() if key != "MOONIE_USAGE_STATE_DIR"}
    assert reader.state_dir(default).parent == tmp_path / "cache" / "moonie-usage"


def test_the_old_setting_names_are_no_longer_read(env, tmp_path):
    # Renamed in 1.0.0: an old name left in the settings must not move the state.
    # Spelled in two parts, so that the check for old names left in the repository does not flag this test.
    prefix = "LUNA" + "_USAGE_"
    old = {**env, f"{prefix}STATE_DIR": str(tmp_path / "old"), f"{prefix}FILE": str(tmp_path / "old.json")}
    assert reader.state_dir(old) == reader.state_dir(env)
    assert reader.usage_path(old) == reader.usage_path(env)


def test_moonie_usage_file_moves_the_reading(env, tmp_path):
    moved = {**env, "MOONIE_USAGE_FILE": str(tmp_path / "elsewhere.json")}
    reader.current(moved, lambda: NOW, lambda folder: answer())
    assert (tmp_path / "elsewhere.json").is_file()


# ---------------------------------------------------------------------- the CLI itself


def scoped_stream():
    return stream(report([limit("weekly_all", 69), limit("weekly_scoped", 3, scope=model_scope("Model A"))]))


def test_the_cli_is_run_from_the_path_in_the_state_folder_with_its_flags(env, claude):
    claude.answer(scoped_stream())
    record, note = reader.current(env, lambda: NOW)
    assert note == "fresh"
    assert record["seven_day"]["used_percentage"] == 69.0
    assert [row["name"] for row in reader.usage.scoped_rows(record)] == ["Model A"]
    (call,) = claude.calls()
    assert call["argv"] == list(reader.COMMAND)
    assert call["argv"][:5] == ["-p", "/usage", "--output-format", "stream-json", "--verbose"]
    # The state folder, not the user's project: no project settings, hooks or CLAUDE.md load.
    assert Path(call["cwd"]).resolve() == reader.usage_path(env).parent.resolve()


def test_without_claude_on_the_path_the_reading_says_so(env, tmp_path):
    env["PATH"] = str(tmp_path / "empty")
    record, note = reader.current(env, lambda: NOW)
    assert record is None
    assert note.startswith("`claude` is not on the PATH")


def test_a_cli_that_exits_non_zero_says_its_code_and_message(env, claude):
    claude.answer("", code=3, stderr="Not logged in\n  please run /login\n")
    record, note = reader.current(env, lambda: NOW)
    assert record is None
    assert note == "`claude -p /usage` exited with code 3: Not logged in please run /login"


def test_a_cli_that_never_answers_times_out(env, claude, tmp_path):
    claude.answer(scoped_stream(), sleep=5)
    with pytest.raises(RuntimeError, match=r"gave no answer within 0.5 s"):
        reader.run_cli(tmp_path / "work", env, timeout=0.5)


def test_a_cli_without_a_usage_report_says_a_claude_ai_login_is_needed(env, claude):
    claude.answer(stream())
    record, note = reader.current(env, lambda: NOW)
    assert record is None and "needs a claude.ai login that shows the plan" in note


def test_a_cli_that_prints_garbage_fails_loudly(env, claude):
    claude.answer("Welcome!\n" + scoped_stream())
    record, note = reader.current(env, lambda: NOW)
    assert record is None and note == "line 1 of the /usage stream is not JSON"


# ------------------------------------------------------------- breaker: stale or odd state files


def test_a_young_status_line_reading_whose_windows_have_reset_does_not_cover_the_plan(env):
    # Reproduction: the status line wrote both windows 5 s ago with reset times already past (Claude Code sends the
    # last values it saw); covers() only checks the windows are present, so current() returns that reading, which
    # every view shows as unknown, instead of running the CLI.
    record = {
        "five_hour": {"used_percentage": 10.0, "resets_at": int(NOW - 3600)},
        "seven_day": {"used_percentage": 20.0, "resets_at": int(NOW - 60)},
        "rows": [],
        "source": "statusline",
        "written_at": int(NOW - 5),
    }
    reader.usage.write_atomic(reader.statusline_path(env), record)
    calls = []
    found, note = reader.current(env, lambda: NOW, lambda folder: calls.append(folder) or answer(30))
    assert calls, "the CLI should run when the status-line windows are past their reset"
    assert note == "fresh" and found["seven_day"]["used_percentage"] == 30.0


def test_a_reading_from_the_future_is_not_the_last_good_one(env):
    # Reproduction: usage.json says written_at = NOW + 1 day (clock skew or a corrupted file); when a reading fails,
    # newest() takes it over a real status-line reading from 5 minutes ago, and the plain view says "-86400 s old".
    store(env, NOW + 24 * 3600, 99.0)
    feed(env, NOW - 300, 41.0, five_hour=20.0)
    record, note = reader.current(env, lambda: NOW, failing)
    assert record.get("source") == "statusline", record
    assert record["seven_day"]["used_percentage"] == 41.0


# ------------------------------------------------------------------ the child process, broken on purpose

# A fake claude that starts a grandchild of its own, then never answers: the grandchild beats a heartbeat file until
# it is killed, or until a stop file appears (so a failing test does not leave it running for long).
ORPHAN_FAKE = """
import subprocess, sys, time
from pathlib import Path

here = Path(__file__).resolve().parent
beat, stop = here / "heartbeat", here / "stop"
loop = (
    "import sys, time\\n"
    "from pathlib import Path\\n"
    "beat, stop = Path(sys.argv[1]), Path(sys.argv[2])\\n"
    "for count in range(300):\\n"
    "    if stop.exists():\\n"
    "        break\\n"
    "    beat.write_text(str(count))\\n"
    "    time.sleep(0.1)\\n"
)
subprocess.Popen(
    [sys.executable, "-c", loop, str(beat), str(stop)],
    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
)
time.sleep(30)
"""


def test_a_timed_out_cli_leaves_no_process_of_its_own_behind(env, claude, tmp_path):
    # Repro: a claude that hangs past the time limit after starting a helper process (Claude Code starts several).
    # The reader kills only the claude it started: the helper keeps running, once per timed-out reading.
    (claude.folder / "fake_claude.py").write_text(ORPHAN_FAKE, encoding="utf-8")
    beat = claude.folder / "heartbeat"
    try:
        with pytest.raises(RuntimeError, match="gave no answer"):
            reader.run_cli(tmp_path / "work", env, timeout=1.5)
        time.sleep(0.5)
        before = beat.read_text(encoding="utf-8") if beat.exists() else None
        time.sleep(1.0)
        after = beat.read_text(encoding="utf-8") if beat.exists() else None
        assert before == after, "a process started by the timed-out claude is still running"
    finally:
        (claude.folder / "stop").write_text("", encoding="utf-8")


def test_a_claude_found_through_a_relative_path_entry_still_starts(env, claude, tmp_path, monkeypatch):
    # Repro: PATH=bin, with bin/claude under the current folder. shutil.which finds `bin/claude`, a relative path,
    # then the CLI is started with cwd = the state folder, where `bin/claude` does not exist.
    claude.answer(scoped_stream())
    monkeypatch.chdir(tmp_path)
    env["PATH"] = claude.folder.name
    record, note = reader.current(env, lambda: NOW)
    assert note == "fresh", note


ENV_FAKE = """
import json, os, sys
from pathlib import Path

here = Path(__file__).resolve().parent
seen = {"cwd": os.getcwd(), "config": os.environ.get("CLAUDE_CONFIG_DIR")}
(here / "seen.json").write_text(json.dumps(seen), encoding="utf-8")
sys.stdout.write((here / "answer.txt").read_text(encoding="utf-8"))
"""


def test_a_relative_claude_config_dir_still_names_the_same_folder_for_the_cli(env, claude, tmp_path, monkeypatch):
    # Repro: CLAUDE_CONFIG_DIR=config (relative), run from tmp_path. The child gets it as is, but runs in the state
    # folder, so it reads its login from <state folder>/config: another login, or none.
    (claude.folder / "fake_claude.py").write_text(ENV_FAKE, encoding="utf-8")
    (claude.folder / "answer.txt").write_text(scoped_stream(), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    (tmp_path / "config").mkdir()
    env["CLAUDE_CONFIG_DIR"] = "config"
    reader.current(env, lambda: NOW)
    seen = json.loads((claude.folder / "seen.json").read_text(encoding="utf-8"))
    assert seen["config"] is not None
    assert (Path(seen["cwd"]) / seen["config"]).resolve() == (tmp_path / "config").resolve()


def test_a_cli_that_exits_zero_with_only_an_error_on_stderr_says_that_error(env, claude):
    # Repro: claude exits 0, prints nothing on stdout and its reason on stderr. The note blames the login type and
    # drops the CLI's own message.
    claude.answer("", code=0, stderr="Error: the settings could not be loaded\n")
    record, note = reader.current(env, lambda: NOW)
    assert record is None
    assert "the settings could not be loaded" in note


# ---------------------------------------------------------------------- state folder I/O, broken on purpose


def test_a_fresh_reading_that_cannot_be_stored_is_still_given(env, monkeypatch):
    # Repro: the disk is full (or the state folder read-only) when the fresh reading is written. write_atomic raises
    # OSError, which current() does not catch: the reading just obtained is lost and the caller gets an exception.
    def full(path, record):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(reader.usage, "write_atomic", full)
    record, note = reader.current(env, lambda: NOW, lambda folder: answer(41))
    assert record is not None and record["seven_day"]["used_percentage"] == 41.0


def test_a_state_folder_where_the_lock_cannot_be_made_gives_the_last_good_reading(env, monkeypatch):
    # Repro: the state folder became read-only (permissions, a full or read-only volume) with a good reading in it.
    # take_lock() lets the PermissionError of mkdir escape, so current() raises instead of giving the last good one.
    store(env, NOW - 600, 33.0)
    real_mkdir = Path.mkdir

    def mkdir(self, *args, **kwargs):
        if self.name == reader.lock_path(env).name:
            raise PermissionError(13, "Permission denied", str(self))
        return real_mkdir(self, *args, **kwargs)

    monkeypatch.setattr(Path, "mkdir", mkdir)
    record, note = reader.current(env, lambda: NOW, failing)
    assert record is not None and record["seven_day"]["used_percentage"] == 33.0
    assert note.startswith("last good reading")


# ---------------------------------------------------------------------- the lock, raced on purpose


def test_two_processes_taking_over_one_stale_lock_never_both_hold_it(env, monkeypatch):
    # Repro: a lock left by a killed process; A and B both find it stale. B reads its age, then A removes it and
    # takes a fresh one, then B removes A's fresh lock and takes its own: both run the CLI at once.
    lock = reader.lock_path(env)
    lock.mkdir(parents=True)
    old = time.time() - reader.LOCK_STALE_S - 60
    os.utime(lock, (old, old))
    a_done, b_read = threading.Event(), threading.Event()
    real_stat = Path.stat

    def stat(self, *args, **kwargs):
        found = real_stat(self, *args, **kwargs)
        if self == lock and threading.current_thread().name == "B":
            b_read.set()
            a_done.wait(5)
        return found

    monkeypatch.setattr(Path, "stat", stat)
    held = {}
    b = threading.Thread(target=lambda: held.setdefault("B", reader.take_lock(lock)), name="B")
    b.start()
    assert b_read.wait(5)
    held["A"] = reader.take_lock(lock)
    a_done.set()
    b.join(5)
    assert not (held["A"] and held["B"]), "both processes hold the lock"


def test_a_lock_dated_in_the_future_is_still_taken_over(env):
    # Repro: a killed process left a lock whose time is ahead of this clock (the clock was set back, or the state
    # folder sits on a share whose server clock runs ahead). Its age is negative, so it never counts as stale: every
    # reading waits the full LOCK_STALE_S and then gives up, for ever.
    lock = reader.lock_path(env)
    lock.mkdir(parents=True)
    ahead = time.time() + 3600
    os.utime(lock, (ahead, ahead))
    now = [NOW]

    def sleep(seconds):
        now[0] += seconds

    record, note = reader.current(env, lambda: now[0], lambda folder: answer(9), sleep)
    assert note == "fresh", note


# ---------------------------------------------------------------------- fixes the breakers could not reach


CHILD_ENV_FAKE = """
import json, os, sys
from pathlib import Path

here = Path(__file__).resolve().parent
names = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "KEPT")
(here / "seen.json").write_text(json.dumps({name: os.environ.get(name) for name in names}), encoding="utf-8")
sys.stdout.write((here / "answer.txt").read_text(encoding="utf-8"))
"""


def test_the_cli_runs_without_the_variables_that_would_skip_the_claude_ai_login(env, claude):
    (claude.folder / "fake_claude.py").write_text(CHILD_ENV_FAKE, encoding="utf-8")
    (claude.folder / "answer.txt").write_text(scoped_stream(), encoding="utf-8")
    env.update(ANTHROPIC_API_KEY="k", ANTHROPIC_AUTH_TOKEN="t", CLAUDECODE="1", CLAUDE_CODE_ENTRYPOINT="cli", KEPT="1")
    record, note = reader.current(env, lambda: NOW)
    assert note == "fresh", note
    seen = json.loads((claude.folder / "seen.json").read_text(encoding="utf-8"))
    assert seen == {
        "ANTHROPIC_API_KEY": None,
        "ANTHROPIC_AUTH_TOKEN": None,
        "CLAUDECODE": None,
        "CLAUDE_CODE_ENTRYPOINT": None,
        "KEPT": "1",
    }
    # The caller's own environment keeps them.
    assert env["ANTHROPIC_API_KEY"] == "k"


def test_a_claude_in_the_current_folder_but_not_on_the_path_is_not_run(env, claude, tmp_path, monkeypatch):
    # Windows searches the current folder before the PATH; the reader never does.
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.chdir(claude.folder)
    env["PATH"] = os.pathsep.join(["", str(empty)])
    assert reader.find_claude(env) is None


def test_a_reading_is_dated_when_the_answer_came_back(env):
    now = [NOW]

    def slow(folder):
        now[0] += 30
        return answer(41)

    record, note = reader.current(env, lambda: now[0], slow)
    assert note == "fresh" and record["written_at"] == int(NOW + 30)


def test_a_lock_is_only_released_by_the_one_that_took_it(env):
    lock = reader.lock_path(env)
    token = reader.take_lock(lock)
    assert token
    reader.release_lock(lock, "someone else")
    assert lock.is_dir()
    reader.release_lock(lock, token)
    assert not lock.exists()


# ---------------------------------------------------------------------- round 2: the new lock, raced on purpose


def stale_lock(env):
    """A lock left by a killed process: a folder, no owner file, dated long ago."""
    lock = reader.lock_path(env)
    lock.mkdir(parents=True)
    old = time.time() - reader.LOCK_STALE_S - 60
    os.utime(lock, (old, old))
    return lock


def test_a_lock_whose_owner_file_holds_nan_is_still_taken_over(env):
    # Repro: the owner file reads "<token> nan" (a corrupted or half-written file). float("nan") parses, the age is
    # NaN, and NaN is neither above LOCK_STALE_S nor below -LOCK_AHEAD_S: the lock is never stale, so every reading
    # waits the full LOCK_STALE_S and gives up, for ever.
    lock = stale_lock(env)
    (lock / reader.LOCK_OWNER).write_text("0123abcd nan", encoding="utf-8")
    old = time.time() - reader.LOCK_STALE_S - 60
    os.utime(lock, (old, old))
    now = [NOW]

    def sleep(seconds):
        now[0] += seconds

    record, note = reader.current(env, lambda: now[0], lambda folder: answer(9), sleep)
    assert note == "fresh", note


def test_a_lock_whose_owner_file_cannot_be_written_is_not_left_behind(env, monkeypatch):
    # Repro: the disk is full. make_lock() makes the lock folder, then writing its owner file raises OSError
    # (ENOSPC): current() gives the reason, but the empty lock folder stays. The next reading finds a fresh lock
    # without an owner, dated by its folder, and waits the full LOCK_STALE_S before giving up: every reading of the
    # next LOCK_STALE_S seconds hangs instead of saying why at once.
    store(env, NOW - 600, 33.0)
    real_write = Path.write_text

    def write_text(self, *args, **kwargs):
        if self.name == reader.LOCK_OWNER:
            raise OSError(28, "No space left on device")
        return real_write(self, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", write_text)
    record, note = reader.current(env, lambda: NOW, failing)
    assert "cannot hold the reading lock" in note, note
    waited = []
    record, note = reader.current(env, lambda: NOW + len(waited) * reader.LOCK_PAUSE_S, failing, waited.append)
    assert waited == [], f"the second reading waited {len(waited) * reader.LOCK_PAUSE_S:g} s on a leftover lock"
    assert not reader.lock_path(env).exists(), "the lock folder of the failed owner write was left behind"


def test_a_lock_put_back_after_its_owner_released_it_is_not_left_held(env, monkeypatch):
    # Repro, two processes only: B reads the stale lock's age; C then takes the lock over, reads (from the cache, in
    # milliseconds) and releases it. Order: B renames C's fresh lock away, C's release finds no owner file and does
    # nothing, B sees the renamed lock is fresh and puts it back. Nobody holds the lock any more, yet it stands with
    # C's owner file: every reading waits LOCK_STALE_S and gives up.
    lock = stale_lock(env)
    real_age = reader.lock_age
    taken = {}

    def lock_age(path):
        if threading.current_thread().name == "C":
            return real_age(path)
        if path == lock and "C" not in taken:
            found = real_age(path)
            # C runs its whole takeover between B's stale check and B's rename.
            c = threading.Thread(target=lambda: taken.setdefault("C", reader.take_lock(lock)), name="C")
            c.start()
            c.join(5)
            return found
        if path != lock:
            # B renamed C's lock away; C finishes its reading now and releases.
            reader.release_lock(lock, taken["C"])
        return real_age(path)

    monkeypatch.setattr(reader, "lock_age", lock_age)
    assert reader.take_lock(lock) is None
    assert taken["C"], "C did not take the lock over"
    monkeypatch.setattr(reader, "lock_age", real_age)
    assert reader.take_lock(lock) is not None, "a lock released by its owner was put back and blocks every reading"


@pytest.mark.parametrize("third", ["folder made", "owner written"])
def test_a_lock_put_back_while_a_third_process_takes_it_never_has_two_holders(env, monkeypatch, third):
    # Repro of the gap D7 leaves open, to show its effect: B reads the stale lock's age, C takes it over, B renames
    # C's fresh lock away, and in that moment D finds no lock and makes one. B then puts C's lock back:
    # - D's folder is still empty: the rename replaces it, D writes its owner file into C's lock, and C and D both
    #   hold it;
    # - D's owner file is written: the rename fails, B removes C's lock, and C and D both hold one.
    # Two CLIs run at once, which the lock exists to prevent.
    lock = stale_lock(env)
    real_age = reader.lock_age
    real_write = Path.write_text
    taken = {}
    d_started = threading.Event()
    d_may_write = threading.Event()

    def write_text(self, *args, **kwargs):
        if threading.current_thread().name == "D" and self.name == reader.LOCK_OWNER and third == "folder made":
            d_started.set()
            d_may_write.wait(5)
        return real_write(self, *args, **kwargs)

    def lock_age(path):
        if threading.current_thread().name in ("C", "D"):
            return real_age(path)
        if path == lock and "C" not in taken:
            found = real_age(path)
            c = threading.Thread(target=lambda: taken.setdefault("C", reader.take_lock(lock)), name="C")
            c.start()
            c.join(5)
            return found
        if path != lock:
            d = threading.Thread(target=lambda: taken.setdefault("D", reader.take_lock(lock)), name="D")
            d.start()
            if third == "folder made":
                d_started.wait(5)
                found = real_age(path)
                threading.Thread(target=lambda: (time.sleep(0.2), d_may_write.set())).start()
                d_thread[0] = d
                return found
            d.join(5)
        return real_age(path)

    d_thread = [None]
    monkeypatch.setattr(Path, "write_text", write_text)
    monkeypatch.setattr(reader, "lock_age", lock_age)
    assert reader.take_lock(lock) is None
    if d_thread[0] is not None:
        d_may_write.set()
        d_thread[0].join(5)
    assert taken.get("C") and taken.get("D") is not None, taken
    assert not (taken["C"] and taken["D"]), "two processes hold the reading lock at once"


# ---------------------------------------------------------------------- round 2: running the CLI


def test_temporary_output_files_that_cannot_be_made_give_the_last_good_reading(env, claude, monkeypatch):
    # Repro: the folder that holds the reading is full or read-only (MOONIE_USAGE_FILE may put it outside the state
    # folder, where the lock lives). tempfile.TemporaryFile() raises OSError in run_cli(); usage.reading() only
    # catches RuntimeError, so current() raises and the view says "usage: unknown (...)" instead of the last good
    # reading with its reason.
    store(env, NOW - 600, 33.0)

    def full(*args, **kwargs):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(reader.tempfile, "TemporaryFile", full)
    record, note = reader.current(env, lambda: NOW)
    assert record is not None and record["seven_day"]["used_percentage"] == 33.0
    assert note.startswith("last good reading"), note


def test_a_path_entry_that_cannot_be_searched_does_not_hide_the_next_one(env, claude, tmp_path, monkeypatch):
    # Repro: the PATH holds a folder without search permission before the one with claude (another user's bin, a
    # mount gone stale). Path.is_file() raises PermissionError there rather than returning False (seen on Python
    # 3.12 and 3.13 with a folder in mode 000; simulated here, so that it runs on every OS). find_claude() lets it
    # escape: no claude is found, and the OSError leaves the reading without its last good one.
    locked = tmp_path / "locked"
    locked.mkdir()
    real_is_file = Path.is_file

    def is_file(self):
        if self.parent == locked:
            raise PermissionError(13, "Permission denied", str(self))
        return real_is_file(self)

    monkeypatch.setattr(Path, "is_file", is_file)
    env["PATH"] = os.pathsep.join([str(locked), str(claude.folder)])
    found = reader.find_claude(env)
    assert found is not None and Path(found).parent == claude.folder


def test_a_path_entry_starting_with_a_tilde_names_the_home_folder(env, claude, tmp_path, monkeypatch):
    # Repro: PATH="~/.local/bin:..." written with quotes in a shell profile (the native installer's folder). bash
    # expands the tilde when it searches the PATH, so `claude` runs from the shell; find_claude() makes the entry
    # absolute from the current folder instead (<cwd>/~/.local/bin), finds nothing, and says claude is not on the
    # PATH. It also searches a folder named "~" under the current one.
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    env["HOME"] = env["USERPROFILE"] = str(tmp_path)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    env["PATH"] = os.path.join("~", claude.folder.name)
    found = reader.find_claude(env)
    assert found is not None and Path(found).parent.resolve() == claude.folder.resolve()


# ---------------------------------------------------------------------- round 2: which reading is the last good one


def test_a_status_line_reading_with_every_window_rejected_does_not_hide_an_older_good_one(env):
    # Repro: the status line sends reset times in milliseconds. Since D8 it still writes a reading, holding only
    # `rejected` and no window. When /usage then fails, newest() picks it, being newer, over the CLI reading of ten
    # minutes ago that holds real numbers: the "last good reading" shows every window as unknown.
    store(env, NOW - 600, 33.0)
    reader.usage.write_atomic(
        reader.statusline_path(env),
        {
            "five_hour": None,
            "seven_day": None,
            "rows": [],
            "rejected": ["five_hour: reset time out of range", "seven_day: reset time out of range"],
            "source": "statusline",
            "written_at": int(NOW - 30),
        },
    )
    record, note = reader.current(env, lambda: NOW, failing)
    assert note.startswith("last good reading"), note
    assert record["seven_day"] is not None and record["seven_day"]["used_percentage"] == 33.0


def test_a_reading_stored_while_waiting_for_the_lock_is_the_last_good_one(env):
    # Repro: another process holds the lock past LOCK_STALE_S and stores its reading during the wait. current()
    # then picks the last good reading with the `now` it read before waiting: the reading stored meanwhile is dated
    # after that `now`, counts as one from the future, and loses to an older one (here, a status-line reading).
    feed(env, NOW - 600, week=41.0)
    lock = reader.lock_path(env)
    assert reader.take_lock(lock)
    clock = [NOW]

    def sleep(seconds):
        clock[0] += seconds
        if clock[0] == NOW + 40:
            store(env, clock[0], 77.0)

    record, note = reader.current(env, lambda: clock[0], failing, sleep)
    assert note.startswith("last good reading"), note
    assert record["seven_day"]["used_percentage"] == 77.0
