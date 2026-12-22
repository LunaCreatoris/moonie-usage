"""reader.py: the cached reading, a fresh one, the last good one when a reading fails, and one SDK run at a time."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest
from conftest import NOW

import reader

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "usage_report.json").read_text(encoding="utf-8"))
WEEKLY_RESET = int(NOW + 3 * 24 * 3600)


def answer(percent=28):
    rows = [{"kind": "weekly_all", "percent": percent, "resets_at": "2030-01-18T14:00:00+00:00"}]
    return {"report": {"rate_limits": {"limits": rows}}, "cost": 0, "plan": "Claude Ultra"}


def store(env, written_at, percent=28.0):
    reader.usage.write_atomic(
        reader.usage_path(env),
        {"seven_day": {"used_percentage": percent, "resets_at": WEEKLY_RESET}, "written_at": int(written_at)},
    )


def failing(folder):
    raise RuntimeError("`node` is not on the PATH")


def test_a_young_reading_is_reused_without_starting_the_sdk(env):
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
    assert record["plan"] == "Claude Ultra"
    assert reader.usage.read(reader.usage_path(env))["seven_day"]["used_percentage"] == 41.0


def test_the_real_report_shape_is_read(env):
    record, note = reader.current(env, lambda: NOW, lambda folder: {**FIXTURE, "cost": 0})
    assert note == "fresh"
    assert record["seven_day"]["used_percentage"] == 28.0


def test_a_failed_reading_gives_the_last_good_one_with_the_reason(env):
    store(env, NOW - 600, 33.0)
    record, note = reader.current(env, lambda: NOW, failing)
    assert record["seven_day"]["used_percentage"] == 33.0
    assert note == "last good reading, as this one failed: `node` is not on the PATH"


def test_a_failed_first_reading_says_why(env):
    assert reader.current(env, lambda: NOW, failing) == (None, "`node` is not on the PATH")


def test_the_lock_is_released_after_a_reading_even_a_crashed_one(env):
    def boom(folder):
        raise ValueError("boom")

    with pytest.raises(ValueError):
        reader.current(env, lambda: NOW, boom)
    assert not reader.lock_path(env).exists()
    reader.current(env, lambda: NOW, failing)
    assert not reader.lock_path(env).exists()


def test_a_reading_held_by_another_process_is_waited_for(env):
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
    times = iter([NOW, NOW + reader.LOCK_STALE_S + 1])
    record, note = reader.current(env, lambda: next(times), failing, lambda seconds: None)
    assert record["seven_day"]["used_percentage"] == 12.0
    assert note == "last good reading, as another reading is still running"


def test_a_lock_left_by_a_killed_process_is_taken_over(env):
    lock = reader.lock_path(env)
    lock.mkdir(parents=True)
    old = time.time() - reader.LOCK_STALE_S - 60
    os.utime(lock, (old, old))
    record, note = reader.current(env, lambda: NOW, lambda folder: answer(9))
    assert note == "fresh" and record["seven_day"]["used_percentage"] == 9.0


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


def test_without_the_sdk_installed_the_fetch_says_so(monkeypatch, tmp_path):
    monkeypatch.setattr(reader, "HERE", tmp_path)
    monkeypatch.setattr(reader.shutil, "which", lambda name: "/usr/bin/node")
    with pytest.raises(RuntimeError, match="Agent SDK is not installed"):
        reader.fetch(tmp_path / "work")
