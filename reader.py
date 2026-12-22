"""Read the plan usage, through the Agent SDK installed at the plugin root, and keep the last good reading.

A reading younger than MOONIE_USAGE_CACHE seconds (60) is reused, so several agents asking in a row start the SDK once.
Only one process runs the SDK at a time: the others wait for its reading. When a reading fails, the last good one is
given instead, with its age and the reason.

Personal use only: this runs the official Agent SDK on the user's own login (see the README).
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import usage  # noqa: E402
from platform_dirs import user_cache_dir  # noqa: E402

HERE = Path(__file__).resolve().parent
SDK_FOLDER = Path("node_modules") / "@anthropic-ai" / "claude-agent-sdk"
# A lock older than the reader's own time limit was left by a killed process.
LOCK_STALE_S = usage.TIMEOUT_S + 20
LOCK_PAUSE_S = 0.5


def config_root(env):
    """Claude Code's configuration folder."""
    base = env.get("CLAUDE_CONFIG_DIR")
    return Path(base) if base else Path.home() / ".claude"


def state_dir(env):
    """The plugin's state: the platform's user cache, never the plugin's own folder, which an update replaces.

    Keyed by the configuration folder: two of them are two logins. As a path's bytes, since a folder's name need not
    be text.
    """
    base = (
        Path(env["MOONIE_USAGE_STATE_DIR"])
        if env.get("MOONIE_USAGE_STATE_DIR")
        else user_cache_dir(env=env) / "moonie-usage"
    )
    return base / hashlib.sha256(os.fsencode(config_root(env))).hexdigest()[:16]


def usage_path(env):
    if env.get("MOONIE_USAGE_FILE"):
        return Path(env["MOONIE_USAGE_FILE"])
    return state_dir(env) / "usage.json"


def lock_path(env):
    return state_dir(env) / "reading.lock"


def fetch(folder):
    """Run the SDK reader. usage.py's own reader wants `sdk/node_modules`; here Node resolves up to the plugin root."""
    node = shutil.which("node")
    if node is None:
        raise RuntimeError("`node` is not on the PATH")
    if not (HERE / SDK_FOLDER).is_dir():
        raise RuntimeError("the Agent SDK is not installed: its install failed or was skipped, see the README")
    folder.mkdir(parents=True, exist_ok=True)
    try:
        result = subprocess.run(
            [node, str(HERE / "sdk" / "read_usage.mjs"), str(folder)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=usage.TIMEOUT_S,
            cwd=folder,
            stdin=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired as error:
        raise RuntimeError(f"the SDK gave no answer within {usage.TIMEOUT_S} s") from error
    except OSError as error:
        raise RuntimeError(f"the SDK reader could not start ({type(error).__name__})") from error
    try:
        answer = json.loads(result.stdout.strip().splitlines()[-1])
        if not isinstance(answer, dict):
            raise ValueError("not an object")
    except (IndexError, ValueError) as error:
        raise RuntimeError(f"unreadable SDK answer: {result.stderr.strip()[:200]}") from error
    if answer.get("error"):
        raise RuntimeError(f"SDK error: {answer['error']}")
    if not answer.get("report"):
        raise RuntimeError("the /usage answer carried no usage report (not a claude.ai plan, or its shape changed)")
    return answer


def take_lock(path):
    """Take the lock, or one old enough to have been left by a killed process."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        path.mkdir()
        return True
    except FileExistsError:
        pass
    try:
        if time.time() - path.stat().st_mtime <= LOCK_STALE_S:
            return False
        path.rmdir()
        path.mkdir()
        return True
    except OSError:
        return False


def current(env, clock=time.time, fetch=fetch, sleep=time.sleep):
    """(record, note): a reading younger than the cache window, else a fresh one, else the last good one."""
    usage_env = {**env, "MOONIE_USAGE_FILE": str(usage_path(env))}
    lock = lock_path(env)
    deadline = clock() + LOCK_STALE_S
    # Another process is reading: its reading lands in the cache, which the next try reuses.
    while not take_lock(lock):
        if clock() >= deadline:
            break
        sleep(LOCK_PAUSE_S)
    else:
        try:
            record, note = usage.reading(usage_env, clock(), fetch)
        finally:
            lock.rmdir()
        if record is not None:
            return record, note
        last = usage.read(usage_path(env))
        return (last, f"last good reading, as this one failed: {note}") if last else (None, note)
    last = usage.read(usage_path(env))
    return (last, "last good reading, as another reading is still running") if last else (None, "no reading yet")
