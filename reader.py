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
import signal
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import usage  # noqa: E402
from platform_dirs import user_cache_dir  # noqa: E402

# A lock older than the reader's own time limit was left by a killed process.
LOCK_STALE_S = usage.TIMEOUT_S + 20
LOCK_PAUSE_S = 0.5
# A lock dated further ahead than this was left by a clock that has since gone back: it counts as stale too.
LOCK_AHEAD_S = 5
# The file inside the lock that says who took it and when.
LOCK_OWNER = "owner"
# How long a killed CLI's process tree gets to go, and how much of its error output a note keeps.
KILL_WAIT_S = 5
DETAIL_LENGTH = 200
# Variables that would make the CLI sign in with something else than the claude.ai login, which alone shows the
# plan's usage, or believe it runs inside another Claude Code session. They are dropped from the CLI's environment
# only, never from the caller's.
CHILD_ENV_DROPPED = (
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_AUTH_TOKEN",
    "CLAUDECODE",
    "CLAUDE_CODE_ENTRYPOINT",
    "CLAUDE_CODE_USE_BEDROCK",
    "CLAUDE_CODE_USE_VERTEX",
    "CLAUDE_CODE_USE_FOUNDRY",
)


def config_root(env):
    """Claude Code's configuration folder, as an absolute path: a relative CLAUDE_CONFIG_DIR names a folder from the
    current one, which the CLI, started in the state folder, would not find."""
    base = env.get("CLAUDE_CONFIG_DIR")
    if not base:
        return Path.home() / ".claude"
    return Path(base) if Path(base).is_absolute() else Path(os.path.abspath(base))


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


def find_claude(env):
    """The absolute path of the `claude` the PATH names, or None.

    Only the PATH's own entries are searched, each made absolute (the CLI runs in another folder): never the current
    folder, which Windows would otherwise search first, and an empty entry is skipped.
    """
    path = env.get("PATH", os.environ.get("PATH", os.defpath))
    if os.name == "nt":
        extensions = env.get("PATHEXT", os.environ.get("PATHEXT", ".COM;.EXE;.BAT;.CMD")).split(";")
        names = [f"claude{extension}" for extension in extensions if extension]
    else:
        names = ["claude"]
    for entry in path.split(os.pathsep):
        entry = entry.strip().strip('"')
        if not entry:
            continue
        for name in names:
            candidate = Path(os.path.abspath(entry)) / name
            if candidate.is_file() and os.access(candidate, os.X_OK):
                return str(candidate)
    return None


def child_env(env):
    """The CLI's environment: the caller's, without CHILD_ENV_DROPPED, and with an absolute CLAUDE_CONFIG_DIR."""
    found = {key: value for key, value in env.items() if key not in CHILD_ENV_DROPPED}
    if env.get("CLAUDE_CONFIG_DIR"):
        found["CLAUDE_CONFIG_DIR"] = str(config_root(env))
    return found


# The process tree of the CLI: it starts helpers of its own, which a timeout must stop too. The one place that
# depends on the OS (decision D7): a new session killed as a group on POSIX, a new process group and taskkill /T
# on Windows.
if os.name == "nt":
    TREE_OPTIONS = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}

    def kill_tree(process):
        subprocess.run(
            ["taskkill", "/T", "/F", "/PID", str(process.pid)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        process.kill()

else:
    TREE_OPTIONS = {"start_new_session": True}

    def kill_tree(process):
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except OSError:
            process.kill()


def output_of(handle):
    handle.seek(0)
    return handle.read().decode("utf-8", errors="replace")


def run_cli(folder, env=None, timeout=None):
    """Run the claude CLI found on the PATH in `folder` and parse its /usage stream.

    Its output goes to temporary files, not pipes: a helper the CLI leaves behind cannot then hold a pipe open and
    keep the reader waiting. On a timeout its whole process tree is killed.
    """
    env = dict(os.environ) if env is None else env
    timeout = usage.TIMEOUT_S if timeout is None else timeout
    claude = find_claude(env)
    if claude is None:
        raise RuntimeError("`claude` is not on the PATH: install Claude Code, or start it from a shell that finds it")
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryFile(dir=folder) as out, tempfile.TemporaryFile(dir=folder) as err:
        try:
            process = subprocess.Popen(
                [claude, *COMMAND],
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=err,
                cwd=folder,
                env=child_env(env),
                **TREE_OPTIONS,
            )
        except OSError as error:
            raise RuntimeError(f"`claude` could not start ({type(error).__name__})") from error
        try:
            code = process.wait(timeout=timeout)
        except subprocess.TimeoutExpired as error:
            kill_tree(process)
            try:
                process.wait(timeout=KILL_WAIT_S)
            except subprocess.TimeoutExpired:
                pass
            raise RuntimeError(f"`claude -p /usage` gave no answer within {timeout:g} s") from error
        stdout, stderr = output_of(out), output_of(err)
    detail = " ".join(stderr.split())[:DETAIL_LENGTH]
    if code != 0:
        raise RuntimeError(f"`claude -p /usage` exited with code {code}: {detail or 'no message'}")
    if not stdout.strip() and detail:
        raise RuntimeError(f"`claude -p /usage` gave no answer, only this error: {detail}")
    return usage.parse_stream(stdout)


def statusline_path(env):
    return state_dir(env) / "statusline.json"


def covers(feed, last, now):
    """Whether a status-line reading holds the windows the plan has, still running: the week, and the five hours
    unless the last /usage reading said the plan has none. A window past its reset time covers nothing."""
    if not isinstance(feed, dict) or usage.live(feed.get("seven_day"), now) is None:
        return False
    return usage.live(feed.get("five_hour"), now) is not None or bool((last or {}).get("no_five_hour"))


def newest(now, *records):
    """The newest reading; one dated in the future (clock skew, a corrupted file) only when there is no other."""
    found = [
        record
        for record in records
        if isinstance(record, dict)
        and isinstance(record.get("written_at"), int)
        and not isinstance(record["written_at"], bool)
    ]
    past = [record for record in found if record["written_at"] <= now]
    return max(past or found, key=lambda record: record["written_at"]) if found else None


def lock_age(path):
    """Seconds since the lock was taken: from its owner file, else (a lock being made, or an older one) its folder."""
    try:
        taken = float((path / LOCK_OWNER).read_text(encoding="utf-8").split()[1])
    except (OSError, ValueError, IndexError):
        taken = path.stat().st_mtime
    return time.time() - taken


def stale(age):
    return age > LOCK_STALE_S or age < -LOCK_AHEAD_S


def make_lock(path):
    """The token of a lock just made, or None when another process made it first."""
    try:
        path.mkdir()
    except FileExistsError:
        return None
    token = uuid.uuid4().hex
    try:
        (path / LOCK_OWNER).write_text(f"{token} {time.time()}", encoding="utf-8")
    except FileNotFoundError:
        # Taken over while it was being made.
        return None
    return token


def take_lock(path):
    """The token of the lock, taken, or of one old enough (or dated ahead enough) to have been left by a killed
    process; None while another process holds it. OSError when the state folder cannot hold a lock at all.

    A takeover first renames the stale lock to a name of its own, which only one process can do, then checks that
    what it renamed is still stale: if another process had taken the lock over in between, it is put back.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    token = make_lock(path)
    if token is not None:
        return token
    try:
        if not stale(lock_age(path)):
            return None
        tomb = path.with_name(f"{path.name}.stale-{uuid.uuid4().hex}")
        os.rename(path, tomb)
    except OSError:
        return None
    try:
        kept = stale(lock_age(tomb))
    except OSError:
        kept = True
    if not kept:
        try:
            os.rename(tomb, path)
        except OSError:
            shutil.rmtree(tomb, ignore_errors=True)
        return None
    shutil.rmtree(tomb, ignore_errors=True)
    return make_lock(path)


def release_lock(path, token):
    """Remove the lock, only when it is still the one this token took."""
    owner = path / LOCK_OWNER
    try:
        if owner.read_text(encoding="utf-8").split()[0] != token:
            return
        owner.unlink()
        path.rmdir()
    except (OSError, IndexError):
        pass


def current(env, clock=time.time, fetch=None, sleep=time.sleep):
    """(record, note): a reading younger than the cache window, else a fresh one, else the last good one."""
    if fetch is None:
        fetch = functools.partial(run_cli, env=env)
    usage_env = {**env, "MOONIE_USAGE_FILE": str(usage_path(env))}
    last = usage.read(usage_path(env))
    if usage.young(last, clock(), env):
        return last, "cached"
    feed = usage.read(statusline_path(env))
    now = clock()
    if usage.young(feed, now, env) and covers(feed, last, now):
        no_five_hour = feed.get("five_hour") is None and bool((last or {}).get("no_five_hour"))
        return {**feed, "no_five_hour": no_five_hour}, "cached"
    lock = lock_path(env)
    deadline = clock() + LOCK_STALE_S
    # Another process is reading: its reading lands in the cache, which the next try reuses.
    try:
        token = take_lock(lock)
        while token is None and clock() < deadline:
            sleep(LOCK_PAUSE_S)
            token = take_lock(lock)
    except OSError as error:
        reason = f"the state folder cannot hold the reading lock ({error.strerror or type(error).__name__})"
        good = newest(now, usage.read(usage_path(env)), feed)
        return (good, f"last good reading, as {reason}") if good else (None, reason)
    if token is None:
        good = newest(now, usage.read(usage_path(env)), feed)
        return (good, "last good reading, as another reading is still running") if good else (None, "no reading yet")
    try:
        record, note = usage.reading(usage_env, clock, fetch)
    finally:
        release_lock(lock, token)
    if record is not None:
        return record, note
    good = newest(clock(), usage.read(usage_path(env)), feed)
    return (good, f"last good reading, as this one failed: {note}") if good else (None, note)
