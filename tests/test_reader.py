"""reader.py: the claude CLI run, the cached reading, the status-line reading, the last good one, one run at a time."""

from __future__ import annotations

import contextlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from conftest import NOW, limit, model_scope, report, stream

import reader
from file_lock import FileLock

HERE = Path(reader.__file__).resolve().parent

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


@pytest.mark.parametrize(
    ("cost", "note"),
    [
        (0.0, "fresh"),
        (None, "fresh"),
        (10**400, "fresh, but the reading's cost is not a number (expected 0)"),
        (float("nan"), "fresh, but the reading's cost is not a number (expected 0)"),
        (True, "fresh, but the reading's cost is not a number (expected 0)"),
        ({"usd": 1}, "fresh, but the reading's cost is not a number (expected 0)"),
        (123456789.123, "fresh, but the reading cost 1.23457e+08 USD (expected 0)"),
    ],
    ids=["zero", "none", "huge int", "nan", "bool", "object", "long number"],
)
def test_a_reading_cost_is_type_checked_and_bounded(env, cost, note):
    record, found = reader.current(env, lambda: NOW, lambda folder: {**answer(), "cost": cost})
    assert found == note


def free(env):
    """Whether the reading lock can be taken at once (then it is released again)."""
    other = FileLock(reader.lock_path(env))
    if not other.try_acquire():
        return False
    other.release()
    return True


def held(env):
    """The reading lock, held as another process would hold it."""
    other = FileLock(reader.lock_path(env))
    assert other.try_acquire()
    return other


def test_the_lock_is_released_after_a_reading_even_a_crashed_one(env):
    def boom(folder):
        raise ValueError("boom")

    with pytest.raises(ValueError):
        reader.current(env, lambda: NOW, boom)
    assert free(env)
    reader.current(env, lambda: NOW, failing)
    assert free(env)


def test_a_reading_held_by_another_process_is_waited_for(env):
    store(env, NOW - 600, 10.0)
    lock = held(env)
    pauses = []

    def sleep(seconds):
        # The other process finishes: its reading lands in the cache and its lock goes.
        pauses.append(seconds)
        store(env, NOW, 50.0)
        lock.release()

    record, note = reader.current(env, lambda: NOW, failing, sleep)
    assert pauses == [reader.LOCK_PAUSE_S]
    assert note == "cached" and record["seven_day"]["used_percentage"] == 50.0


def moving_clock():
    """A clock that a fake sleep moves on."""
    now = [NOW]
    return (lambda: now[0]), (lambda seconds: now.__setitem__(0, now[0] + seconds))


def test_a_reading_that_never_ends_gives_the_last_good_one(env):
    store(env, NOW - 600, 12.0)
    lock = held(env)
    clock, sleep = moving_clock()
    record, note = reader.current(env, clock, failing, sleep, clock)
    lock.release()
    assert clock() >= NOW + reader.LOCK_WAIT_S
    assert record["seven_day"]["used_percentage"] == 12.0
    assert note == "last good reading, as another reading is still running"


def test_a_reading_that_never_ends_with_nothing_stored_says_so(env):
    lock = held(env)
    clock, sleep = moving_clock()
    assert reader.current(env, clock, failing, sleep, clock) == (None, "no reading yet")
    lock.release()


# A holder in a process of its own: it takes the lock, says so, keeps it HOLD seconds (or until killed), logs when it
# held it, then releases.
HOLDER = """
import json, sys, time
sys.path.insert(0, sys.argv[1])
from file_lock import FileLock
path, log, hold = sys.argv[2], sys.argv[3], float(sys.argv[4])
lock = FileLock(path)
while not lock.try_acquire():
    time.sleep(0.01)
start = time.monotonic()
print("held", flush=True)
time.sleep(hold)
end = time.monotonic()
lock.release()
with open(log, "a", encoding="utf-8") as stream:
    stream.write(json.dumps([start, end]) + "\\n")
"""


STARTED = []


@pytest.fixture(autouse=True)
def no_holder_left():
    """Every holder process a test started is stopped and its pipe closed, even when the test fails."""
    yield
    while STARTED:
        process = STARTED.pop()
        process.kill()
        process.wait(10)
        process.stdout.close()


def holder(env, tmp_path, hold):
    script = tmp_path / "holder.py"
    script.write_text(HOLDER, encoding="utf-8")
    process = subprocess.Popen(
        [sys.executable, str(script), str(HERE), str(reader.lock_path(env)), str(tmp_path / "held.jsonl"), str(hold)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        text=True,
    )
    STARTED.append(process)
    return process


def wait_free(env, seconds=5):
    """Whether the lock becomes free within `seconds` (Windows may release a dead holder's lock a moment late)."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if free(env):
            return True
        time.sleep(0.02)
    return False


def test_a_lock_held_by_a_killed_process_is_free_at_once(env, tmp_path):
    reader.lock_path(env).parent.mkdir(parents=True)
    process = holder(env, tmp_path, 60)
    assert process.stdout.readline().strip() == "held"
    assert not free(env)
    # SIGKILL on POSIX, TerminateProcess on Windows: the holder gets no chance to release anything.
    process.kill()
    process.wait(10)
    assert wait_free(env)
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


def refuse_lock_file(env, monkeypatch, error):
    real_open = os.open

    def opener(path, *args, **kwargs):
        if Path(path) == reader.lock_path(env):
            raise error
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr(os, "open", opener)


def test_a_state_folder_where_the_lock_cannot_be_made_gives_the_last_good_reading(env, monkeypatch):
    # Repro: the state folder became read-only (permissions, a full or read-only volume) with a good reading in it.
    # The lock file cannot be made: current() gives the last good reading rather than raising.
    store(env, NOW - 600, 33.0)
    refuse_lock_file(env, monkeypatch, PermissionError(13, "Permission denied"))
    record, note = reader.current(env, lambda: NOW, failing)
    assert record is not None and record["seven_day"]["used_percentage"] == 33.0
    assert note.startswith("last good reading")


# ---------------------------------------------------------------------- the lock, raced on purpose


def overlaps(tmp_path):
    spans = sorted(json.loads(line) for line in (tmp_path / "held.jsonl").read_text(encoding="utf-8").splitlines())
    return spans, [(one, two) for one, two in zip(spans, spans[1:], strict=False) if two[0] < one[1]]


def test_two_processes_never_hold_the_reading_lock_at_once(env, tmp_path):
    # Was: two processes taking over one stale lock. Two real processes race for the lock; their spans of holding it
    # never overlap.
    reader.lock_path(env).parent.mkdir(parents=True)
    processes = [holder(env, tmp_path, 0.3) for _ in range(2)]
    for process in processes:
        process.wait(30)
    spans, crossed = overlaps(tmp_path)
    assert len(spans) == 2 and crossed == [], spans


def test_a_lock_file_dated_in_the_future_does_not_block_a_reading(env):
    # Was: a lock folder dated ahead of the clock was never stale. A lock file's date means nothing to the OS lock.
    lock = reader.lock_path(env)
    lock.parent.mkdir(parents=True)
    lock.write_bytes(b"")
    ahead = time.time() + 3600
    os.utime(lock, (ahead, ahead))
    clock, sleep = moving_clock()
    record, note = reader.current(env, clock, lambda folder: answer(9), sleep)
    assert note == "fresh", note


# ---------------------------------------------------------------------- fixes the breakers could not reach


CHILD_ENV_FAKE = """
import json, os, sys
from pathlib import Path

here = Path(__file__).resolve().parent
names = ["ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL"]
names += ["CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "KEPT"]
(here / "seen.json").write_text(json.dumps({name: os.environ.get(name) for name in names}), encoding="utf-8")
sys.stdout.write((here / "answer.txt").read_text(encoding="utf-8"))
"""


def test_the_cli_runs_without_the_variables_that_would_skip_the_claude_ai_login(env, claude):
    (claude.folder / "fake_claude.py").write_text(CHILD_ENV_FAKE, encoding="utf-8")
    (claude.folder / "answer.txt").write_text(scoped_stream(), encoding="utf-8")
    env.update(
        ANTHROPIC_API_KEY="k",
        ANTHROPIC_AUTH_TOKEN="t",
        ANTHROPIC_BASE_URL="https://proxy.invalid",
        CLAUDECODE="1",
        CLAUDE_CODE_ENTRYPOINT="cli",
        KEPT="1",
    )
    record, note = reader.current(env, lambda: NOW)
    assert note == "fresh", note
    seen = json.loads((claude.folder / "seen.json").read_text(encoding="utf-8"))
    assert seen == {
        "ANTHROPIC_API_KEY": None,
        "ANTHROPIC_AUTH_TOKEN": None,
        "ANTHROPIC_BASE_URL": None,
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


def test_a_lock_is_only_released_by_the_one_that_holds_it(env):
    lock = held(env)
    someone_else = FileLock(reader.lock_path(env))
    someone_else.release()
    assert not free(env)
    with pytest.raises(BlockingIOError):
        with FileLock(reader.lock_path(env)):
            pass
    lock.release()
    assert free(env)
    with FileLock(reader.lock_path(env)):
        assert not free(env)
    assert free(env)


# ---------------------------------------------------------------------- round 2: the new lock, raced on purpose


def test_a_lock_file_holding_garbage_does_not_block_a_reading(env):
    # Was: an owner file holding "<token> nan" made the lock never stale. The lock file's content means nothing.
    lock = reader.lock_path(env)
    lock.parent.mkdir(parents=True)
    lock.write_text("0123abcd nan", encoding="utf-8")
    clock, sleep = moving_clock()
    record, note = reader.current(env, clock, lambda folder: answer(9), sleep)
    assert note == "fresh", note


@pytest.mark.parametrize("cause", ["full disk", "a folder in its place"])
def test_a_lock_file_that_cannot_be_used_gives_the_reason_at_once_every_time(env, monkeypatch, cause):
    # Was: a failed owner write left an empty lock folder that made the next reading wait. A lock file that cannot be
    # opened gives the reason (and the last good reading) at once, on every reading, without waiting.
    store(env, NOW - 600, 33.0)
    if cause == "full disk":
        refuse_lock_file(env, monkeypatch, OSError(28, "No space left on device"))
    else:
        reader.lock_path(env).mkdir(parents=True)
    for _ in range(2):
        waited = []
        record, note = reader.current(env, lambda: NOW, failing, waited.append)
        assert waited == [], "a reading waited on a lock file that cannot be used"
        assert "cannot hold the reading lock" in note, note
        assert record["seven_day"]["used_percentage"] == 33.0


def test_a_lock_released_by_its_holder_is_free_for_the_next_process(env, tmp_path):
    # Was: a lock put back after its owner released it stayed held. Once a real holder releases, the next one gets it.
    reader.lock_path(env).parent.mkdir(parents=True)
    process = holder(env, tmp_path, 0.2)
    assert process.stdout.readline().strip() == "held"
    assert not free(env)
    process.wait(30)
    assert free(env)


@pytest.mark.parametrize("race", ["three racing", "a holder killed while two wait"])
def test_racing_processes_never_hold_the_reading_lock_at_once(env, tmp_path, race):
    # Was: a lock put back while a third process takes it had two holders. Three real processes race; when one is
    # killed while holding, the two others still take turns.
    reader.lock_path(env).parent.mkdir(parents=True)
    victim = None
    if race == "a holder killed while two wait":
        victim = holder(env, tmp_path, 60)
        assert victim.stdout.readline().strip() == "held"
    processes = [holder(env, tmp_path, 0.3) for _ in range(2 if victim else 3)]
    if victim is not None:
        time.sleep(0.3)
        victim.kill()
        victim.wait(10)
    for process in processes:
        process.wait(30)
    spans, crossed = overlaps(tmp_path)
    assert len(spans) == len(processes) and crossed == [], spans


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
    # Repro: another process holds the lock past LOCK_WAIT_S and stores its reading during the wait. current()
    # then picks the last good reading with the `now` it read before waiting: the reading stored meanwhile is dated
    # after that `now`, counts as one from the future, and loses to an older one (here, a status-line reading).
    feed(env, NOW - 600, week=41.0)
    lock = held(env)
    clock = [NOW]

    def sleep(seconds):
        clock[0] += seconds
        if clock[0] == NOW + 40:
            store(env, clock[0], 77.0)

    record, note = reader.current(env, lambda: clock[0], failing, sleep, lambda: clock[0])
    lock.release()
    assert note.startswith("last good reading"), note
    assert record["seven_day"]["used_percentage"] == 77.0


# ---------------------------------------------------------------------- the OS file lock, end to end


def test_the_folder_lock_of_earlier_versions_is_removed(env):
    folder = reader.state_dir(env)
    (folder / "reading.lock").mkdir(parents=True)
    (folder / "reading.lock" / "owner").write_text("abc 1", encoding="utf-8")
    (folder / "reading.lock.stale-0123abcd").mkdir()
    record, note = reader.current(env, lambda: NOW, lambda folder: answer(9))
    assert note == "fresh", note
    assert sorted(entry.name for entry in folder.iterdir() if entry.name.startswith("reading.lock")) == []


@pytest.mark.parametrize("name", ["reading.lockX", "reading.lock.stale-", "reading.lock.stale-xyz", "reading.lock.bak"])
def test_a_folder_named_only_like_the_old_lock_is_left_alone(env, name):
    # Only `reading.lock` and `reading.lock.stale-<hex>` are leftovers of earlier versions; a folder whose name merely
    # starts like them belongs to someone else.
    folder = reader.state_dir(env)
    (folder / name).mkdir(parents=True)
    reader.current(env, lambda: NOW, lambda folder: answer(9))
    assert (folder / name).is_dir()


def test_two_readings_started_at_once_run_the_cli_once(env, claude):
    # Two real processes ask at the same time; the second waits for the first one's reading and reuses it.
    claude.answer(scoped_stream(), sleep=1.0)
    child = {**os.environ, **env}
    readings = [
        subprocess.Popen(
            [sys.executable, str(HERE / "status.py")], env=child, stdout=subprocess.PIPE, stdin=subprocess.DEVNULL
        )
        for _ in range(2)
    ]
    outputs = [process.communicate(timeout=60)[0].decode("utf-8") for process in readings]
    assert len(claude.calls()) == 1, outputs
    assert all("seven-day: 69%" in output for output in outputs), outputs


# ---------------------------------------------------------------------- the CLI's output and helpers, bounded

# A fake claude that starts a helper of its own, then answers and exits 0: the helper beats a heartbeat file until
# it is killed, or until a stop file appears.
HELPER_FAKE = ORPHAN_FAKE.replace("time.sleep(30)", "sys.stdout.write((here / 'answer.txt').read_text())")


@pytest.mark.skipif(os.name == "nt", reason="Windows keeps the helpers of a CLI that exited: see decision D7")
def test_a_successful_reading_leaves_no_helper_of_the_cli_behind(env, claude, tmp_path):
    (claude.folder / "fake_claude.py").write_text(HELPER_FAKE, encoding="utf-8")
    (claude.folder / "answer.txt").write_text(scoped_stream(), encoding="utf-8")
    beat = claude.folder / "heartbeat"
    try:
        answer = reader.run_cli(tmp_path / "work", env)
        assert answer["report"]["rate_limits"]["limits"][0]["percent"] == 69
        time.sleep(0.5)
        before = beat.read_text(encoding="utf-8") if beat.exists() else None
        time.sleep(1.0)
        after = beat.read_text(encoding="utf-8") if beat.exists() else None
        assert before == after, "a helper of the claude that answered is still running"
    finally:
        (claude.folder / "stop").write_text("", encoding="utf-8")


FLOOD_FAKE = """
import sys
chunk = "x" * 65536
for _ in range(100000):
    sys.stdout.write(chunk)
"""


def test_a_cli_that_prints_without_end_is_stopped_at_the_output_cap(env, claude, tmp_path, monkeypatch):
    (claude.folder / "fake_claude.py").write_text(FLOOD_FAKE, encoding="utf-8")
    monkeypatch.setattr(reader, "OUTPUT_CAP_BYTES", 1024 * 1024)
    started = time.monotonic()
    with pytest.raises(RuntimeError, match="printed more than 1 MiB"):
        reader.run_cli(tmp_path / "work", env, timeout=30)
    assert time.monotonic() - started < 20


def test_a_cli_that_printed_past_the_output_cap_and_exited_is_refused(env, claude, tmp_path, monkeypatch):
    claude.answer(scoped_stream() + " " * 4096)
    monkeypatch.setattr(reader, "OUTPUT_CAP_BYTES", 1024)
    with pytest.raises(RuntimeError, match="printed more than"):
        reader.run_cli(tmp_path / "work", env)


# ---------------------------------------------------------------------- round 3: the CLI run, bounded on every path

# A fake claude that floods its error output, then hangs: 4 MiB on stderr, then no answer for 30 s.
STDERR_FLOOD_FAKE = """
import sys, time
chunk = "x" * 65536
for _ in range(64):
    sys.stderr.write(chunk)
sys.stderr.flush()
time.sleep(30)
"""


def test_a_cli_that_floods_its_error_output_is_stopped_at_the_output_cap(env, claude, tmp_path, monkeypatch):
    # Repro: only stdout's size is polled (wait_for checks `out`, never `err`). A CLI writing past the cap on stderr
    # is not stopped: it fills the disk until the time limit, and the reading then fails with "gave no answer",
    # not the cap D7 promises for "the CLI's output".
    (claude.folder / "fake_claude.py").write_text(STDERR_FLOOD_FAKE, encoding="utf-8")
    monkeypatch.setattr(reader, "OUTPUT_CAP_BYTES", 1024 * 1024)
    with pytest.raises(RuntimeError, match="printed more than 1 MiB"):
        reader.run_cli(tmp_path / "work", env, timeout=6)


@pytest.mark.parametrize(
    "fault",
    [KeyboardInterrupt(), OSError(5, "Input/output error")],
    ids=["interrupted (Ctrl-C)", "output size unreadable"],
)
def test_a_reading_that_ends_while_the_cli_runs_leaves_no_cli_behind(env, claude, tmp_path, monkeypatch, fault):
    # Repro: the CLI runs in a session of its own, so the caller's Ctrl-C never reaches it, and wait_for() kills
    # its tree only on the time limit or the cap. An exception raised while waiting (KeyboardInterrupt from Ctrl-C
    # on `just status`, an OSError from fstat on a failing disk) unwinds run_cli() and leaves the CLI running.
    claude.answer(scoped_stream(), sleep=30)
    started = []
    real_popen = subprocess.Popen

    def popen(*args, **kwargs):
        process = real_popen(*args, **kwargs)
        started.append(process)
        return process

    def size_of(handle):
        raise fault

    monkeypatch.setattr(reader.subprocess, "Popen", popen)
    monkeypatch.setattr(reader, "size_of", size_of)
    try:
        with pytest.raises((KeyboardInterrupt, RuntimeError)):
            reader.run_cli(tmp_path / "work", env, timeout=20)
        (process,) = started
        time.sleep(0.5)
        assert process.poll() is not None, "the claude CLI is still running after the reading ended"
    finally:
        for process in started:
            if process.poll() is None:
                process.kill()
                process.wait()


# ---------------------------------------------------------------------- round 3: which reading is the last good one


@pytest.mark.parametrize("bad", [50_000.0, -5.0], ids=["above MAX_PERCENT", "negative"])
def test_a_reading_whose_percents_no_view_shows_does_not_hide_an_older_good_one(env, bad):
    # Repro: has_numbers() takes any finite percent as a number, while usage.live(), which both views use, shows a
    # percent out of 0..MAX_PERCENT as unknown. A cached reading holding only such a percent (a corrupted cache,
    # D8) is newer, so newest() picks it over an older status-line reading with real numbers: the "last good
    # reading" shows every window as unknown, which D7 says never happens.
    feed(env, NOW - 600, week=41.0)
    store(env, NOW - 120, bad)
    record, note = reader.current(env, lambda: NOW, failing)
    assert note.startswith("last good reading"), note
    assert reader.usage.live(record.get("seven_day"), NOW) is not None, record
    assert record["seven_day"]["used_percentage"] == 41.0, record


# ---------------------------------------------------------------------- round 4: the reader itself is stopped

# A fake claude that writes its process id, then hangs as a CLI with no network would, until its own time limit.
PID_FAKE = """
import os, time
from pathlib import Path

(Path(__file__).resolve().parent / "pid").write_text(str(os.getpid()))
time.sleep(30)
"""


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


@pytest.mark.skipif(os.name == "nt", reason="SIGTERM and SIGHUP are POSIX signals; Windows has neither")
@pytest.mark.parametrize("name", ["SIGTERM", "SIGHUP"])
def test_a_reader_stopped_by_a_signal_leaves_no_cli_behind(env, claude, tmp_path, name):
    # Repro: the CLI runs in a session of its own (D7), so a signal sent to the reader's process group never reaches
    # it, and Python's default SIGTERM and SIGHUP end the reader at once, without the `except BaseException` that
    # stops the CLI. Claude Code's Bash tool stopping a command (its time limit, the user's Esc), `kill`, or a
    # closed terminal under `just status` all leave a `claude -p /usage` running, a hung one for good.
    import signal

    (claude.folder / "fake_claude.py").write_text(PID_FAKE, encoding="utf-8")
    pid_file = claude.folder / "pid"
    child = {**os.environ, **env}
    status = subprocess.Popen(
        [sys.executable, str(HERE / "status.py")],
        env=child,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    pid = None
    try:
        deadline = time.monotonic() + 20
        while not (pid_file.exists() and pid_file.read_text(encoding="utf-8")):
            assert time.monotonic() < deadline, "the fake claude never started"
            assert status.poll() is None, "status.py ended before the CLI started"
            time.sleep(0.05)
        pid = int(pid_file.read_text(encoding="utf-8"))
        status.send_signal(getattr(signal, name))
        status.wait(timeout=10)
        time.sleep(0.5)
        assert not alive(pid), f"the claude CLI still runs after {name} stopped the reader"
    finally:
        if status.poll() is None:
            status.kill()
            status.wait()
        if pid is not None and alive(pid):
            os.kill(pid, signal.SIGKILL)


# How long Claude Code's Bash tool lets a command run by default (two minutes) before it stops it: the skill's
# command must end within it, or the agent gets no output at all.
BASH_TOOL_TIMEOUT_S = 120


def test_a_reading_queued_behind_a_hung_one_ends_within_the_bash_tool_time_limit(env):
    # Repro: the claude CLI hangs (no network). Agent A holds the lock while its CLI runs to the time limit and is
    # killed (TIMEOUT_S + KILL_WAIT_S); agent B, waiting, then gets the lock, finds no young reading (A's failed) and
    # runs a CLI of its own to the time limit too: 2 * 65 s = 130 s, past the Bash tool's 120 s. The tool stops B,
    # which shows nothing (and, see the test above, leaves its CLI running).
    lock = held(env)
    clock, move = moving_clock()
    start = clock()
    hung = reader.usage.TIMEOUT_S + reader.KILL_WAIT_S

    def sleep(seconds):
        move(seconds)
        if clock() - start >= hung:
            lock.release()

    def fetch(folder):
        move(hung)
        raise RuntimeError("`claude -p /usage` gave no answer within 60 s")

    try:
        reader.current(env, clock, fetch, sleep, clock)
    finally:
        lock.release()
    assert clock() - start < BASH_TOOL_TIMEOUT_S, f"the reading took {clock() - start:g} s"


# ---------------------------------------------------------------------- round 4 fixes: stop signals, a fresh failure


def test_the_stop_signal_handlers_are_restored_after_the_cli_runs(env, claude, tmp_path):
    import signal

    seen = []

    def mine(number, frame):
        seen.append(number)

    before = {number: signal.signal(number, mine) for number in reader.STOP_SIGNALS}
    try:
        claude.answer(scoped_stream())
        reader.run_cli(tmp_path / "work", env)
        assert all(signal.getsignal(number) is mine for number in reader.STOP_SIGNALS)
    finally:
        for number, handler in before.items():
            signal.signal(number, handler)
    assert seen == []


def test_an_ignored_stop_signal_stays_ignored_while_the_cli_runs():
    import signal

    number = reader.STOP_SIGNALS[0]
    before = signal.signal(number, signal.SIG_IGN)
    try:
        with reader.stopped_by_signals():
            assert signal.getsignal(number) is signal.SIG_IGN
            signal.raise_signal(number)
        assert signal.getsignal(number) is signal.SIG_IGN
    finally:
        signal.signal(number, before)


def test_a_stop_signal_goes_to_the_previous_handler_and_fails_the_reading_when_it_goes_on():
    import signal

    number = reader.STOP_SIGNALS[0]
    seen = []
    before = signal.signal(number, lambda found, frame: seen.append(found))
    try:
        with pytest.raises(RuntimeError, match="stopped by SIG"), reader.stopped_by_signals():
            signal.raise_signal(number)
            time.sleep(1)
            pytest.fail("the stop signal did not end the CLI's run")
        assert seen == [number]
    finally:
        signal.signal(number, before)


def test_a_fresh_failure_is_reused_without_running_the_cli_again(env):
    store(env, NOW - 600, 33.0)
    calls = []

    def hung(folder):
        calls.append(folder)
        raise RuntimeError("`claude -p /usage` gave no answer within 60 s")

    reader.current(env, lambda: NOW, hung)
    record, note = reader.current(env, lambda: NOW + 30, hung)
    assert len(calls) == 1
    assert record["seven_day"]["used_percentage"] == 33.0
    assert note == "last good reading, as a reading just failed: `claude -p /usage` gave no answer within 60 s"
    reader.current(env, lambda: NOW + 120, hung)
    assert len(calls) == 2, "a failure older than the cache window must not stop a new reading"


def test_a_fresh_failure_without_a_good_reading_says_why(env):
    reader.current(env, lambda: NOW, failing)
    assert reader.current(env, lambda: NOW + 1, lambda folder: pytest.fail("the CLI ran again")) == (
        None,
        "`claude` is not on the PATH",
    )


def test_a_reading_stored_after_a_failure_wins_over_it(env):
    reader.current(env, lambda: NOW, failing)
    store(env, NOW + 5, 44.0)
    record, note = reader.current(env, lambda: NOW + 70, lambda folder: answer(45))
    assert note == "fresh" and record["seven_day"]["used_percentage"] == 45.0


def test_a_waiter_reuses_the_failure_of_the_reading_it_waited_for(env):
    store(env, NOW - 600, 12.0)
    lock = held(env)
    clock, move = moving_clock()

    def sleep(seconds):
        move(seconds)
        if clock() >= NOW + 10 and lock is not None:
            reader.keep_failure(env, clock(), "`claude -p /usage` gave no answer within 60 s")
            lock.release()

    try:
        record, note = reader.current(env, clock, lambda folder: pytest.fail("the CLI ran again"), sleep)
    finally:
        lock.release()
    assert record["seven_day"]["used_percentage"] == 12.0
    assert note == "last good reading, as a reading just failed: `claude -p /usage` gave no answer within 60 s"


# ---------------------------------------------------------------------- round 5: stop signals that still leak the CLI

# A fake claude that never answers and beats a heartbeat file itself until it is killed, or until a stop file appears
# (so a failing test does not leave it running for long). OS neutral: no process id is checked.
BEAT_FAKE = """
import time
from pathlib import Path

here = Path(__file__).resolve().parent
beat, stop = here / "heartbeat", here / "stop"
for count in range(300):
    if stop.exists():
        break
    beat.write_text(str(count))
    time.sleep(0.1)
"""


def beating(beat):
    """Whether the fake claude still runs: its heartbeat moves within a second."""
    before = beat.read_text(encoding="utf-8") if beat.exists() else None
    time.sleep(1.0)
    after = beat.read_text(encoding="utf-8") if beat.exists() else None
    return before != after


def test_a_second_stop_signal_during_the_cleanup_still_kills_the_cli(env, claude, tmp_path, monkeypatch):
    # Repro: a closed terminal sends SIGHUP twice (the kernel to the foreground group, then the shell to its jobs),
    # and an impatient user presses Esc or Ctrl-Break twice. The first signal raises Stopped and the cleanup starts
    # killing the CLI's tree, but the handler is still armed: the second signal raises Stopped again inside the
    # cleanup, before the kill is sent, and the CLI, in a session of its own, keeps running for good.
    import signal

    (claude.folder / "fake_claude.py").write_text(BEAT_FAKE, encoding="utf-8")
    beat = claude.folder / "heartbeat"
    number = reader.STOP_SIGNALS[0]
    real_wait, real_kill = reader.wait_for, reader.kill_tree
    second = []

    def wait_then_stop(process, out, err, timeout):
        deadline = time.monotonic() + 20
        while not beat.exists():
            assert time.monotonic() < deadline, "the fake claude never started"
            time.sleep(0.05)
        signal.raise_signal(number)
        return real_wait(process, out, err, timeout)

    def kill_after_a_second_signal(process):
        if not second:
            second.append(number)
            signal.raise_signal(number)
        real_kill(process)

    monkeypatch.setattr(reader, "wait_for", wait_then_stop)
    monkeypatch.setattr(reader, "kill_tree", kill_after_a_second_signal)
    seen = []
    before = signal.signal(number, lambda found, frame: seen.append(found))
    try:
        with pytest.raises(RuntimeError, match="stopped by SIG"):
            reader.run_cli(tmp_path / "work", env, timeout=20)
        time.sleep(0.5)
        assert not beating(beat), "the claude CLI still runs after a second stop signal during the cleanup"
    finally:
        signal.signal(number, before)
        (claude.folder / "stop").write_text("", encoding="utf-8")


def test_a_stop_signal_while_the_cli_starts_still_kills_it(env, claude, tmp_path, monkeypatch):
    # Repro: the handlers are set before the CLI starts, but the process is only known to the cleanup once Popen has
    # returned. A stop signal landing while Popen runs (Python runs the handler once fork and exec return, inside
    # Popen) raises Stopped out of Popen: the CLI is running, nothing holds it, and nothing kills it.
    import signal

    (claude.folder / "fake_claude.py").write_text(BEAT_FAKE, encoding="utf-8")
    beat = claude.folder / "heartbeat"
    number = reader.STOP_SIGNALS[0]
    real_popen = subprocess.Popen
    fired = []

    class SignalledPopen(real_popen):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            if not fired:
                fired.append(number)
                signal.raise_signal(number)

    monkeypatch.setattr(reader.subprocess, "Popen", SignalledPopen)
    seen = []
    before = signal.signal(number, lambda found, frame: seen.append(found))
    try:
        with pytest.raises(RuntimeError, match="stopped by SIG"):
            reader.run_cli(tmp_path / "work", env, timeout=20)
        time.sleep(2.0)
        assert not beating(beat), "the claude CLI still runs after a stop signal landed while it started"
    finally:
        signal.signal(number, before)
        (claude.folder / "stop").write_text("", encoding="utf-8")


# ---------------------------------------------------------------------- round 5: a fresh failure, reused


def test_a_reading_dated_in_the_future_does_not_defeat_a_fresh_failure(env):
    # Repro: the clock was set back (it ran an hour ahead, or a cache file holds a date to come), so the stored
    # reading is dated after the failure although it was stored before it. just_failed() takes it for "a reading
    # stored since" and lets every reading queued behind a hung CLI run its own, one time limit each: the measure of
    # D7 is gone until a reading succeeds.
    store(env, NOW + 3600, 33.0)
    calls = []

    def hung(folder):
        calls.append(folder)
        raise RuntimeError("`claude -p /usage` gave no answer within 60 s")

    reader.current(env, lambda: NOW, hung)
    record, note = reader.current(env, lambda: NOW + 30, hung)
    assert len(calls) == 1, "a reading dated in the future made the CLI run again within the cache window"
    assert note == "last good reading, as a reading just failed: `claude -p /usage` gave no answer within 60 s"
    assert record["seven_day"]["used_percentage"] == 33.0


# ---------------------------------------------------------------------- round 5 fixes: stop signals, clocks, stop()


@pytest.mark.skipif(os.name == "nt", reason="SIGHUP is a POSIX signal; Windows has none")
def test_two_sighups_in_a_row_end_the_reader_by_sighup_with_no_cli_left(env, claude, tmp_path):
    # A closed terminal sends SIGHUP twice, a few milliseconds apart (the kernel, then the shell). The reader ends
    # with SIGHUP's status, prints no traceback, and leaves no CLI running.
    import signal

    (claude.folder / "fake_claude.py").write_text(PID_FAKE, encoding="utf-8")
    pid_file = claude.folder / "pid"
    status = subprocess.Popen(
        [sys.executable, str(HERE / "status.py")],
        env={**os.environ, **env},
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    pid = None
    try:
        deadline = time.monotonic() + 20
        while not (pid_file.exists() and pid_file.read_text(encoding="utf-8")):
            assert time.monotonic() < deadline, "the fake claude never started"
            assert status.poll() is None, "status.py ended before the CLI started"
            time.sleep(0.05)
        pid = int(pid_file.read_text(encoding="utf-8"))
        status.send_signal(signal.SIGHUP)
        time.sleep(0.05)
        if status.poll() is None:
            status.send_signal(signal.SIGHUP)
        _, errors = status.communicate(timeout=10)
        time.sleep(0.5)
        assert status.returncode == -signal.SIGHUP, status.returncode
        assert errors == b"", errors
        assert not alive(pid), "the claude CLI still runs after two SIGHUPs"
    finally:
        if status.poll() is None:
            status.kill()
            status.communicate()
        if pid is not None and alive(pid):
            os.kill(pid, signal.SIGKILL)


def test_the_lock_wait_is_measured_on_the_monotonic_clock(env, monkeypatch):
    # The wall clock set back during the wait (NTP, a user) must neither stretch it nor cut it: FileLock.acquire
    # measures it with time.monotonic.
    lock = held(env)
    wall = [NOW]

    def going_back():
        wall[0] -= 3600
        return wall[0]

    monkeypatch.setattr(time, "time", going_back)
    try:
        started = time.monotonic()
        assert not FileLock(reader.lock_path(env)).acquire(0.3, time.sleep, 0.05)
        assert 0.3 <= time.monotonic() - started < 5
    finally:
        lock.release()


def test_a_wall_clock_set_back_does_not_stretch_the_wait_for_another_reading(env):
    store(env, NOW - 600, 12.0)
    lock = held(env)
    ticks, sleep = moving_clock()
    wall = [NOW]

    def going_back():
        wall[0] -= 1
        return wall[0]

    try:
        record, note = reader.current(env, going_back, failing, sleep, ticks)
    finally:
        lock.release()
    assert ticks() - NOW == pytest.approx(reader.LOCK_WAIT_S, abs=reader.LOCK_PAUSE_S)
    assert note == "last good reading, as another reading is still running"
    assert record["seven_day"]["used_percentage"] == 12.0


def test_a_cli_that_outlives_its_kill_is_stopped_once_within_the_budget(env, claude, tmp_path, monkeypatch):
    # A CLI that the kill does not end in KILL_WAIT_S: the time limit stops it, then the cleanup saw it still
    # running and stopped it again, KILL_WAIT_S more, past BUDGET_S. stop() runs once per process.
    (claude.folder / "fake_claude.py").write_text(PID_FAKE, encoding="utf-8")
    killed = []
    real_kill = reader.kill_tree
    monkeypatch.setattr(reader, "kill_tree", killed.append)
    monkeypatch.setattr(reader, "KILL_WAIT_S", 0.2)
    try:
        with pytest.raises(RuntimeError, match="no answer within"):
            reader.run_cli(tmp_path / "work", env, timeout=0.5)
        assert len(killed) == 1, f"stop() ran {len(killed)} times for one CLI"
    finally:
        for process in killed:
            real_kill(process)
            process.wait(10)


# ---------------------------------------------------------------------- round 6: Ctrl-C while the CLI starts


def test_a_ctrl_c_while_the_cli_starts_still_kills_it(env, claude, tmp_path, monkeypatch):
    # Repro: round 5 made a stop signal landing inside Popen safe, but Ctrl-C (SIGINT) still raised wherever it
    # landed. Python runs the SIGINT handler once fork and exec return, inside Popen's own code, so KeyboardInterrupt
    # left Popen before `process` was bound, StopGuard had no process to kill, and the CLI, in a session of its own
    # that the terminal's Ctrl-C never reaches, kept running. A real SIGINT is delivered here inside Popen, right
    # after the child exists: StopGuard only records it, Popen returns, and the CLI is killed as soon as it is known.
    import signal

    (claude.folder / "fake_claude.py").write_text(BEAT_FAKE, encoding="utf-8")
    beat = claude.folder / "heartbeat"
    real_execute = subprocess.Popen._execute_child

    def execute_then_ctrl_c(self, *args, **kwargs):
        real_execute(self, *args, **kwargs)
        signal.raise_signal(signal.SIGINT)

    monkeypatch.setattr(subprocess.Popen, "_execute_child", execute_then_ctrl_c)
    try:
        with ctrl_c_handler(), pytest.raises(KeyboardInterrupt):
            reader.run_cli(tmp_path / "work", env, timeout=20)
            pytest.fail("the Ctrl-C did not end the reading")
        monkeypatch.undo()
        time.sleep(2.0)
        assert not beating(beat), "the claude CLI still runs after a Ctrl-C landed while it started"
    finally:
        (claude.folder / "stop").write_text("", encoding="utf-8")


@pytest.mark.skipif(os.name == "nt", reason="SIGHUP is a POSIX signal; Windows has none")
def test_sighups_sent_until_the_reader_ends_leave_no_cli_and_no_traceback(env, claude, tmp_path):
    # Coverage: the 50 ms gap of the test above usually lets the reader end before its second SIGHUP. Here SIGHUPs go
    # out without pause until the reader is gone, so that several land during the cleanup and the handlers' restore.
    import signal

    (claude.folder / "fake_claude.py").write_text(PID_FAKE, encoding="utf-8")
    pid_file = claude.folder / "pid"
    status = subprocess.Popen(
        [sys.executable, str(HERE / "status.py")],
        env={**os.environ, **env},
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    pid = None
    try:
        deadline = time.monotonic() + 20
        while not (pid_file.exists() and pid_file.read_text(encoding="utf-8")):
            assert time.monotonic() < deadline, "the fake claude never started"
            assert status.poll() is None, "status.py ended before the CLI started"
            time.sleep(0.05)
        pid = int(pid_file.read_text(encoding="utf-8"))
        sent, deadline = 0, time.monotonic() + 10
        while status.poll() is None and time.monotonic() < deadline:
            with contextlib.suppress(ProcessLookupError):
                os.kill(status.pid, signal.SIGHUP)
                sent += 1
        _, errors = status.communicate(timeout=10)
        time.sleep(0.5)
        assert sent >= 2, f"only {sent} SIGHUP reached the reader"
        assert status.returncode == -signal.SIGHUP, status.returncode
        assert errors == b"", errors
        assert not alive(pid), "the claude CLI still runs after a stream of SIGHUPs"
    finally:
        if status.poll() is None:
            status.kill()
            status.communicate()
        if pid is not None and alive(pid):
            os.kill(pid, signal.SIGKILL)


# ---------------------------------------------------------------------- round 6 fixes: Ctrl-C handled by StopGuard


@contextlib.contextmanager
def ctrl_c_handler(handler=None):
    """SIGINT set to `handler` (Python's own KeyboardInterrupt by default) for the test, whatever the runner set."""
    import signal

    before = signal.signal(signal.SIGINT, signal.default_int_handler if handler is None else handler)
    try:
        yield
    finally:
        signal.signal(signal.SIGINT, before)


def test_ctrl_c_is_guarded_like_the_stop_signals():
    import signal

    assert reader.GUARDED_SIGNALS[0] == signal.SIGINT
    assert set(reader.STOP_SIGNALS) <= set(reader.GUARDED_SIGNALS)


def test_a_real_ctrl_c_while_the_cli_starts_kills_it_and_ends_as_a_ctrl_c(env, claude, tmp_path, monkeypatch):
    # A real SIGINT, delivered inside Popen once the child exists: StopGuard records it, kills the CLI as soon as its
    # process is known, and raises KeyboardInterrupt once the handlers are back, without the reading's own failure.
    import signal

    (claude.folder / "fake_claude.py").write_text(BEAT_FAKE, encoding="utf-8")
    beat = claude.folder / "heartbeat"
    real_popen = subprocess.Popen

    class CtrlCPopen(real_popen):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            signal.raise_signal(signal.SIGINT)

    monkeypatch.setattr(reader.subprocess, "Popen", CtrlCPopen)
    try:
        with ctrl_c_handler(), pytest.raises(KeyboardInterrupt) as raised:
            reader.run_cli(tmp_path / "work", env, timeout=20)
            pytest.fail("the Ctrl-C did not end the reading")
        assert raised.value.__suppress_context__, "the reading's failure is shown under the Ctrl-C"
        assert signal.getsignal(signal.SIGINT) is not signal.SIG_IGN
        time.sleep(0.5)
        assert not beating(beat), "the claude CLI still runs after a Ctrl-C landed while it started"
    finally:
        (claude.folder / "stop").write_text("", encoding="utf-8")


def test_a_real_ctrl_c_while_the_cli_runs_kills_it_and_restores_the_handler(env, claude, tmp_path, monkeypatch):
    import signal

    (claude.folder / "fake_claude.py").write_text(BEAT_FAKE, encoding="utf-8")
    beat = claude.folder / "heartbeat"
    real_wait = reader.wait_for

    def wait_then_ctrl_c(process, out, err, timeout):
        deadline = time.monotonic() + 20
        while not beat.exists():
            assert time.monotonic() < deadline, "the fake claude never started"
            time.sleep(0.05)
        signal.raise_signal(signal.SIGINT)
        # The handler only records and kills: the wait goes on and ends because the CLI dies.
        return real_wait(process, out, err, timeout)

    monkeypatch.setattr(reader, "wait_for", wait_then_ctrl_c)
    try:
        with ctrl_c_handler():
            with pytest.raises(KeyboardInterrupt):
                reader.run_cli(tmp_path / "work", env, timeout=20)
            assert signal.getsignal(signal.SIGINT) is signal.default_int_handler
        time.sleep(0.5)
        assert not beating(beat), "the claude CLI still runs after a Ctrl-C while it ran"
    finally:
        (claude.folder / "stop").write_text("", encoding="utf-8")


def test_an_ignored_ctrl_c_stays_ignored_and_the_reading_goes_on(env, claude, tmp_path, monkeypatch):
    import signal

    claude.answer(scoped_stream())
    real_wait = reader.wait_for

    def wait_with_a_ctrl_c(process, out, err, timeout):
        assert signal.getsignal(signal.SIGINT) is signal.SIG_IGN
        signal.raise_signal(signal.SIGINT)
        return real_wait(process, out, err, timeout)

    monkeypatch.setattr(reader, "wait_for", wait_with_a_ctrl_c)
    with ctrl_c_handler(signal.SIG_IGN):
        assert reader.run_cli(tmp_path / "work", env)["report"]["rate_limits"]["limits"][0]["percent"] == 69
        assert signal.getsignal(signal.SIGINT) is signal.SIG_IGN


def test_a_ctrl_c_whose_handler_goes_on_fails_the_reading():
    import signal

    seen = []
    with ctrl_c_handler(lambda found, frame: seen.append(found)):
        with pytest.raises(RuntimeError, match="stopped by SIGINT"), reader.stopped_by_signals():
            signal.raise_signal(signal.SIGINT)
        assert seen == [signal.SIGINT]


def test_a_ctrl_c_during_the_swap_of_the_handlers_puts_them_all_back(monkeypatch):
    # A Ctrl-C landing in __enter__, once SIGINT is ours but before the other signals are: Python raises it from the
    # handler of a signal not swapped yet, or right after a swap. Whatever was swapped must go back, or a dead guard
    # would swallow those signals for the rest of the program.
    import signal

    real_signal = signal.signal
    before = {number: signal.getsignal(number) for number in reader.GUARDED_SIGNALS}
    calls = []

    def interrupted(number, handler):
        found = real_signal(number, handler)
        calls.append(number)
        if len(calls) == 2:
            raise KeyboardInterrupt
        return found

    monkeypatch.setattr(reader.signal, "signal", interrupted)
    with ctrl_c_handler(), pytest.raises(KeyboardInterrupt), reader.stopped_by_signals():
        pytest.fail("the guard went on after a Ctrl-C during its swap")
    monkeypatch.undo()
    assert {number: signal.getsignal(number) for number in reader.GUARDED_SIGNALS if number != signal.SIGINT} == {
        number: handler for number, handler in before.items() if number != signal.SIGINT
    }


def test_a_ctrl_c_during_the_restore_still_restores_every_handler(monkeypatch):
    # Ctrl-C's handler is given back last, so a Ctrl-C raised by it, as soon as it is back, finds every other handler
    # already restored; the KeyboardInterrupt then goes on.
    import signal

    seen = []

    def mine(number, frame):
        seen.append(number)

    before = {number: signal.signal(number, mine) for number in reader.STOP_SIGNALS}
    real_signal = signal.signal
    restored = []

    def interrupted(number, handler):
        found = real_signal(number, handler)
        restored.append(number)
        if number == signal.SIGINT:
            raise KeyboardInterrupt
        return found

    try:
        with ctrl_c_handler():
            with pytest.raises(KeyboardInterrupt), reader.stopped_by_signals():
                monkeypatch.setattr(reader.signal, "signal", interrupted)
            monkeypatch.undo()
            assert restored and restored[-1] == signal.SIGINT, restored
            assert all(signal.getsignal(number) is mine for number in reader.STOP_SIGNALS)
            assert signal.getsignal(signal.SIGINT) is signal.default_int_handler
    finally:
        monkeypatch.undo()
        for number, handler in before.items():
            signal.signal(number, handler)
    assert seen == []


# A terminal's Ctrl-C reaches the foreground process with Python's own SIGINT handler set, whatever the test runner
# had (a runner started in the background has SIGINT ignored, which its children would inherit).
AS_IN_A_TERMINAL = (
    "import runpy, signal, sys; signal.signal(signal.SIGINT, signal.default_int_handler); "
    "sys.argv = [sys.argv[1]]; runpy.run_path(sys.argv[0], run_name='__main__')"
)


@pytest.mark.skipif(os.name == "nt", reason="a console Ctrl-C cannot be sent to one process alone on Windows")
def test_a_ctrl_c_to_status_py_leaves_no_cli_and_ends_as_a_ctrl_c(env, claude, tmp_path):
    import signal

    (claude.folder / "fake_claude.py").write_text(PID_FAKE, encoding="utf-8")
    pid_file = claude.folder / "pid"
    status = subprocess.Popen(
        [sys.executable, "-c", AS_IN_A_TERMINAL, str(HERE / "status.py")],
        env={**os.environ, **env},
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    pid = None
    try:
        deadline = time.monotonic() + 20
        while not (pid_file.exists() and pid_file.read_text(encoding="utf-8")):
            assert time.monotonic() < deadline, "the fake claude never started"
            assert status.poll() is None, "status.py ended before the CLI started"
            time.sleep(0.05)
        pid = int(pid_file.read_text(encoding="utf-8"))
        status.send_signal(signal.SIGINT)
        _, errors = status.communicate(timeout=10)
        time.sleep(0.5)
        assert not alive(pid), "the claude CLI still runs after a Ctrl-C stopped the reader"
        # Python ends on an uncaught KeyboardInterrupt by SIGINT itself, as a Ctrl-C always did.
        assert status.returncode == -signal.SIGINT, status.returncode
        text = errors.decode("utf-8", errors="replace")
        assert text.rstrip().endswith("KeyboardInterrupt"), text
        assert "During handling" not in text, text
    finally:
        if status.poll() is None:
            status.kill()
            status.communicate()
        if pid is not None and alive(pid):
            os.kill(pid, signal.SIGKILL)
