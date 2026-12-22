"""Read the plan usage by running the user's own claude CLI, and keep the last good reading.

The reading runs `claude -p /usage --output-format stream-json --verbose`: Claude Code's own local /usage command,
with the login Claude Code already has, so no model request and no token spent. It runs in the plugin's state
folder, with no setting sources and no MCP servers, so that no project, hook or server of the user's is loaded.

A reading younger than MOONIE_USAGE_CACHE seconds (60) is reused, so several agents asking in a row run the CLI once;
a status-line reading (statusline.py) that young is used too, when it covers the windows the plan has. Only one
process runs the CLI at a time: the others wait for its reading. When a reading fails, the last good one is given
instead, with its age and the reason.
"""

from __future__ import annotations

import functools
import hashlib
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import usage  # noqa: E402
from platform_dirs import user_cache_dir  # noqa: E402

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


# The CLI's own flags: a local command, no session transcript, no setting source, no MCP server.
COMMAND = (
    "-p",
    "/usage",
    "--output-format",
    "stream-json",
    "--verbose",
    "--setting-sources",
    "",
    "--strict-mcp-config",
    "--no-session-persistence",
)


def run_cli(folder, env=None, timeout=None):
    """Run the claude CLI found on the PATH in `folder` and parse its /usage stream."""
    env = dict(os.environ) if env is None else env
    timeout = usage.TIMEOUT_S if timeout is None else timeout
    claude = shutil.which("claude", path=env.get("PATH"))
    if claude is None:
        raise RuntimeError("`claude` is not on the PATH: install Claude Code, or start it from a shell that finds it")
    folder.mkdir(parents=True, exist_ok=True)
    try:
        result = subprocess.run(
            [claude, *COMMAND],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            cwd=folder,
            env=env,
            stdin=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired as error:
        raise RuntimeError(f"`claude -p /usage` gave no answer within {timeout:g} s") from error
    except OSError as error:
        raise RuntimeError(f"`claude` could not start ({type(error).__name__})") from error
    if result.returncode != 0:
        detail = " ".join(result.stderr.split())[:200]
        raise RuntimeError(f"`claude -p /usage` exited with code {result.returncode}: {detail or 'no message'}")
    return usage.parse_stream(result.stdout)


def statusline_path(env):
    return state_dir(env) / "statusline.json"


def covers(feed, last):
    """Whether a status-line reading holds the windows the plan has: the week, and the five hours unless the last
    /usage reading said the plan has none."""
    if not isinstance(feed, dict) or feed.get("seven_day") is None:
        return False
    return feed.get("five_hour") is not None or bool((last or {}).get("no_five_hour"))


def newest(*records):
    found = [record for record in records if isinstance(record, dict) and isinstance(record.get("written_at"), int)]
    return max(found, key=lambda record: record["written_at"]) if found else None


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


def current(env, clock=time.time, fetch=None, sleep=time.sleep):
    """(record, note): a reading younger than the cache window, else a fresh one, else the last good one."""
    if fetch is None:
        fetch = functools.partial(run_cli, env=env)
    usage_env = {**env, "MOONIE_USAGE_FILE": str(usage_path(env))}
    last = usage.read(usage_path(env))
    if usage.young(last, clock(), env):
        return last, "cached"
    feed = usage.read(statusline_path(env))
    if usage.young(feed, clock(), env) and covers(feed, last):
        no_five_hour = feed.get("five_hour") is None and bool((last or {}).get("no_five_hour"))
        return {**feed, "no_five_hour": no_five_hour}, "cached"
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
        good = newest(usage.read(usage_path(env)), feed)
        return (good, f"last good reading, as this one failed: {note}") if good else (None, note)
    good = newest(usage.read(usage_path(env)), feed)
    return (good, "last good reading, as another reading is still running") if good else (None, "no reading yet")
