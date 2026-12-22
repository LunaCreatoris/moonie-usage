"""Read the plan usage by running the user's own claude CLI, and keep the last good reading.

The reading runs `claude -p /usage --output-format stream-json --verbose`: Claude Code's own local /usage command,
with the login Claude Code already has, so no model request and no token spent. It runs in the plugin's state
folder, with no setting sources and no MCP servers, so that no project, hook or server of the user's is loaded.

A reading younger than MOONIE_USAGE_CACHE seconds (60) is reused, so several agents asking in a row run the CLI once;
a status-line reading (statusline.py) that young is used too, when it covers the windows the plan has. Only one
process runs the CLI at a time (an OS file lock, file_lock.py): the others wait for its reading, within a budget
that keeps a reading under the Bash tool's time limit. When a reading fails, the last good one is given instead, with
its age and the reason, and that failure is reused for the cache window rather than running the CLI again.
"""

from __future__ import annotations

import contextlib
import functools
import hashlib
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import weakref
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import usage  # noqa: E402
from file_lock import FileLock  # noqa: E402
from platform_dirs import user_cache_dir  # noqa: E402

# How long a killed CLI's process tree gets to go, and how much of its error output a note keeps.
KILL_WAIT_S = 5
DETAIL_LENGTH = 200
# The most one reading may take, waiting for another process's reading plus running the CLI: 10 s under the two
# minutes Claude Code's Bash tool gives a command, which stops it past them with no output at all (decision D7).
BUDGET_S = 110
# How long a reading waits for another process's reading: what the budget leaves once the CLI's own time limit and
# the kill of its tree are set aside, so that running the CLI after the wait still fits.
LOCK_WAIT_S = BUDGET_S - usage.TIMEOUT_S - KILL_WAIT_S
LOCK_PAUSE_S = 0.5
# The folder lock of earlier versions, removed when found (decision D9).
OLD_LOCK = "reading.lock"
OLD_LOCK_NAME = re.compile(r"reading\.lock(?:\.stale-[0-9a-f]+)?\Z")
# A /usage answer is a few kilobytes: past this much output, stdout and stderr together, the CLI is stopped and the
# reading fails.
OUTPUT_CAP_BYTES = 16 * 1024 * 1024
# How often a running CLI's output size is checked.
POLL_S = 0.05
# Variables that would make the CLI sign in with something else than the claude.ai login, which alone shows the
# plan's usage, send its requests to another server, or believe it runs inside another Claude Code session. They are
# dropped from the CLI's environment only, never from the caller's.
CHILD_ENV_DROPPED = (
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_AUTH_TOKEN",
    "ANTHROPIC_BASE_URL",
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
    return state_dir(env) / "usage.lock"


def failure_path(env):
    """The last failed reading: its time and reason, reused for the cache window instead of running the CLI again."""
    return state_dir(env) / "failure.json"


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
        # A shell expands a leading ~ when it searches the PATH; so does this.
        entry = os.path.expanduser(entry) if entry.startswith("~") else entry
        for name in names:
            candidate = Path(os.path.abspath(entry)) / name
            try:
                if candidate.is_file() and os.access(candidate, os.X_OK):
                    return str(candidate)
            except OSError:
                # A folder that cannot be searched (no permission, a mount gone stale): on to the next entry.
                continue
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

    def kill_leftovers(process):
        # Not on Windows: once the CLI has exited, its process id can be given to an unrelated process at once, and
        # taskkill /T would stop that one. A job object would do it (ROADMAP).
        pass

else:
    TREE_OPTIONS = {"start_new_session": True}

    def kill_tree(process):
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except OSError:
            process.kill()

    def kill_leftovers(process):
        # The CLI's session keeps its id while any helper of it lives, so no unrelated process can be hit; with
        # none left, killpg finds nothing.
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except OSError:
            pass


# The signals that stop a command, beside Ctrl-C: Claude Code's Bash tool, `kill` and a closed terminal send them
# (SIGTERM, SIGHUP), and a console's Ctrl-Break on Windows (SIGBREAK). Each OS has only some of them (decision D7).
STOP_SIGNALS = tuple(getattr(signal, name) for name in ("SIGTERM", "SIGHUP", "SIGBREAK") if hasattr(signal, name))

# What StopGuard handles: Ctrl-C (SIGINT, every OS has it) the same way as the stop signals.
GUARDED_SIGNALS = (signal.SIGINT, *STOP_SIGNALS)


class StopGuard:
    """While the CLI runs, Ctrl-C and the stop signals are recorded, never raised: a handler that raised (Python's
    own KeyboardInterrupt included) could land anywhere, inside Popen before the CLI's process is known, inside the
    cleanup before the kill is sent, or inside the restore of the handlers, and leave the CLI running or a traceback
    behind (decision D7).

    The handler records the first signal and, once the CLI's process is known (`watch`), kills its tree itself; a
    signal that came while the CLI started is acted on as soon as its process is known. Killing twice is harmless.
    On exit, the handlers there were before are put back, then the recorded signal is delivered again under them:
    by default a stop signal ends the process with its conventional status and Ctrl-C raises KeyboardInterrupt, as
    they would have without the guard. A signal set to be ignored (nohup) stays ignored. Only the main thread can
    set handlers: elsewhere, nothing changes.
    """

    def __init__(self):
        self.number = None
        self.process = None
        self.previous = {}

    def handler(self, number, frame):
        # Only records and kills: a second signal during the cleanup or the restore just records again.
        if self.number is None:
            self.number = number
        self.kill()

    def kill(self):
        process = self.process
        # A reaped process's id may already be another process's: only a CLI not yet reaped is killed here.
        if process is None or process.returncode is not None:
            return
        with contextlib.suppress(Exception):
            kill_tree(process)

    def watch(self, process):
        """The CLI's process, once Popen has returned: killed at once when a signal came while it started."""
        self.process = process
        if self.number is not None:
            self.kill()

    def forget(self):
        """The CLI is reaped: nothing is left for the handler to kill."""
        self.process = None

    def __enter__(self):
        try:
            for number in GUARDED_SIGNALS:
                before = signal.getsignal(number)
                if before is signal.SIG_IGN:
                    continue
                # Kept before the swap: whatever lands between the two, the restore puts this one back.
                self.previous[number] = before
                signal.signal(number, self.handler)
        except ValueError:
            # Not the main thread: no handler can be set, and none was.
            self.previous.clear()
        except BaseException:
            # A signal not swapped yet went to its own handler, which raised (Ctrl-C before the swap): the CLI has not
            # started, so the handlers are put back and the exception goes on.
            self.restore()
            raise
        return self

    def restore(self):
        """Put back the handlers there were before, Ctrl-C's last. Ours only records, so a signal still ours cannot
        interrupt the loop; one already given back goes to the handler there was before, as after the run, and if
        that handler raises (Ctrl-C), the swap is tried again, the rest is restored, and the exception goes on."""
        previous, self.previous = self.previous, {}
        raised = None
        for number, handler in reversed(previous.items()):
            wanted = signal.SIG_DFL if handler is None else handler
            while True:
                try:
                    signal.signal(number, wanted)
                    break
                except (ValueError, TypeError, OSError) as error:
                    # signal.signal's own errors: trying again would fail again.
                    raised = raised or error
                    break
                except BaseException as error:
                    # A handler given back raised, before or after the swap: swapping again is harmless.
                    raised = raised or error
        if raised is not None:
            raise raised

    def __exit__(self, kind, error, trace):
        self.forget()
        self.restore()
        if self.number is None:
            return False
        try:
            # Python runs the handler there was before inside raise_signal, so what it raises comes from here.
            signal.raise_signal(self.number)
        except BaseException as raised:
            # Ctrl-C ends the program as it would have without the guard: only its KeyboardInterrupt is shown, not
            # the failure of the reading the kill caused.
            raise raised from None
        if kind is not None and issubclass(kind, KeyboardInterrupt):
            # A KeyboardInterrupt already on its way goes on as it is, never swallowed.
            return False
        # The handler there was before chose to go on: this reading ends as failed.
        raise RuntimeError(f"the reading was stopped by {signal.Signals(self.number).name}") from None


def stopped_by_signals():
    """The guard of Ctrl-C and the stop signals while the CLI runs (StopGuard), as a context manager."""
    return StopGuard()


def output_of(handle):
    handle.seek(0)
    return handle.read(OUTPUT_CAP_BYTES + 1).decode("utf-8", errors="replace")


def too_much():
    return RuntimeError(
        f"`claude -p /usage` printed more than {OUTPUT_CAP_BYTES / 2**20:g} MiB, far more than a /usage answer"
    )


def size_of(handle):
    return os.fstat(handle.fileno()).st_size


# The processes stop() has already run for: a second stop() of one would wait KILL_WAIT_S again, past BUDGET_S.
STOPPED = weakref.WeakSet()


def stop(process):
    """Kill the CLI's tree and wait KILL_WAIT_S for it to go, once per process."""
    if process in STOPPED:
        return
    STOPPED.add(process)
    kill_tree(process)
    try:
        process.wait(timeout=KILL_WAIT_S)
    except subprocess.TimeoutExpired:
        pass


def printed(out, err):
    """How much the CLI has printed, its error output included."""
    return size_of(out) + size_of(err)


def wait_for(process, out, err, timeout):
    """The CLI's exit code; RuntimeError, with its tree killed, past the time limit or the output cap."""
    deadline = time.monotonic() + timeout
    while True:
        try:
            return process.wait(timeout=max(0.0, min(POLL_S, deadline - time.monotonic())))
        except subprocess.TimeoutExpired as error:
            if printed(out, err) > OUTPUT_CAP_BYTES:
                stop(process)
                raise too_much() from error
            if time.monotonic() >= deadline:
                stop(process)
                raise RuntimeError(f"`claude -p /usage` gave no answer within {timeout:g} s") from error


def start(claude, folder, env, out, err):
    """Start the CLI. The process object is made before Popen runs, so that whatever leaves Popen once the child
    exists (an exception raised after the fork) still finds it and kills its tree: nothing else knows the child."""
    popen = subprocess.Popen
    process = popen.__new__(popen) if isinstance(popen, type) else None
    options = dict(stdin=subprocess.DEVNULL, stdout=out, stderr=err, cwd=folder, env=child_env(env), **TREE_OPTIONS)
    try:
        if process is None:
            return popen([claude, *COMMAND], **options)
        process.__init__([claude, *COMMAND], **options)
        return process
    except BaseException as error:
        if getattr(process, "pid", None) is not None and getattr(process, "returncode", 0) is None:
            stop(process)
        if isinstance(error, OSError):
            raise RuntimeError(f"`claude` could not start ({type(error).__name__})") from error
        raise


def run_cli(folder, env=None, timeout=None):
    """Run the claude CLI found on the PATH in `folder` and parse its /usage stream.

    Its output goes to temporary files, not pipes: a helper the CLI leaves behind cannot then hold a pipe open and
    keep the reader waiting. On a timeout, past OUTPUT_CAP_BYTES of output, or on any exception while it runs
    (an OSError), or on Ctrl-C or a stop signal (StopGuard), its whole process tree is killed; after a normal exit, the
    helpers it left are (kill_leftovers).
    """
    env = dict(os.environ) if env is None else env
    timeout = usage.TIMEOUT_S if timeout is None else timeout
    claude = find_claude(env)
    if claude is None:
        raise RuntimeError("`claude` is not on the PATH: install Claude Code, or start it from a shell that finds it")
    with stopped_by_signals() as guard:
        return run_in(claude, folder, env, timeout, guard)


def run_in(claude, folder, env, timeout, guard):
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryFile(dir=folder) as out, tempfile.TemporaryFile(dir=folder) as err:
            if guard.number is not None:
                # Stopped before the CLI started: it is not started at all.
                raise RuntimeError("the reading was stopped before the CLI started")
            process = start(claude, folder, env, out, err)
            try:
                guard.watch(process)
                code = wait_for(process, out, err, timeout)
            except BaseException:
                # Ctrl-C, a failing disk, anything: the CLI runs in a session of its own, so nothing else stops it.
                # A KeyboardInterrupt goes on as it is; an OSError becomes the reading's failure below.
                if process.poll() is None:
                    stop(process)
                else:
                    kill_leftovers(process)
                raise
            finally:
                if process.returncode is not None:
                    guard.forget()
            kill_leftovers(process)
            if printed(out, err) > OUTPUT_CAP_BYTES:
                raise too_much()
            stdout, stderr = output_of(out), output_of(err)
    except OSError as error:
        raise RuntimeError(
            f"the CLI's output could not be kept in {folder} ({error.strerror or type(error).__name__})"
        ) from error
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


def has_numbers(record, now):
    """Whether a reading holds at least one window the views show (usage.live): one whose windows were all rejected,
    out of range or past their reset shows nothing."""
    windows = [record.get("five_hour"), record.get("seven_day")]
    if isinstance(record.get("rows"), list):
        windows += record["rows"]
    return any(usage.live(window, now) is not None for window in windows)


def newest(now, *records):
    """The newest reading, preferring one with numbers over one without, then one dated in the past over one dated in
    the future (clock skew, a corrupted file)."""
    found = [
        record
        for record in records
        if isinstance(record, dict)
        and isinstance(record.get("written_at"), int)
        and not isinstance(record["written_at"], bool)
    ]
    if not found:
        return None
    return max(found, key=lambda record: (has_numbers(record, now), record["written_at"] <= now, record["written_at"]))


def clear_old_locks(env):
    """Remove what the folder lock of earlier versions left: `reading.lock` and its `reading.lock.stale-<hex>` copies,
    by their exact names. Harmless when another process of an earlier version still runs: at worst it runs the CLI
    once more."""
    folder = state_dir(env)
    try:
        found = [entry for entry in folder.iterdir() if OLD_LOCK_NAME.match(entry.name) and entry.is_dir()]
    except OSError:
        return
    for entry in found:
        shutil.rmtree(entry, ignore_errors=True)


def keep_failure(env, now, reason):
    """Record a failed reading, so that the readings of the next cache window give it instead of running the CLI
    again: a hung CLI then costs one time limit per window, not one per reading queued behind it."""
    try:
        usage.write_atomic(failure_path(env), {"written_at": int(now), "reason": reason})
    except OSError:
        pass


def just_failed(env, last, now):
    """(record, note) from a failure younger than the cache window and newer than the last stored reading, or None.

    Only a reading stored between the failure and now defeats it: one dated in the future (a clock set back, a
    corrupted file) was not stored since, whatever its date says."""
    failure = usage.read(failure_path(env))
    if not usage.young(failure, now, env) or not isinstance(failure.get("reason"), str):
        return None
    stored = last.get("written_at") if isinstance(last, dict) else None
    if isinstance(stored, int | float) and not isinstance(stored, bool) and failure["written_at"] < stored <= now:
        return None
    reason = failure["reason"]
    good = newest(now, last, usage.read(statusline_path(env)))
    return (good, f"last good reading, as a reading just failed: {reason}") if good else (None, reason)


def current(env, clock=time.time, fetch=None, sleep=time.sleep, monotonic=time.monotonic):
    """(record, note): a reading younger than the cache window, else a fresh one, else the last good one.

    `clock` dates the readings (the wall clock); `monotonic` measures the wait for the lock, which a wall clock set
    back or forward would stretch or cut."""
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
    failed = just_failed(env, last, now)
    if failed:
        return failed
    clear_old_locks(env)
    lock = FileLock(lock_path(env))
    # Another process is reading: its reading lands in the cache, which usage.reading() reuses once the lock is ours.
    try:
        held = lock.acquire(LOCK_WAIT_S, sleep, LOCK_PAUSE_S, monotonic)
    except OSError as error:
        reason = f"the state folder cannot hold the reading lock ({error.strerror or type(error).__name__})"
        good = newest(clock(), usage.read(usage_path(env)), feed)
        return (good, f"last good reading, as {reason}") if good else (None, reason)
    if not held:
        good = newest(clock(), usage.read(usage_path(env)), feed)
        return (good, "last good reading, as another reading is still running") if good else (None, "no reading yet")
    try:
        failed = just_failed(env, usage.read(usage_path(env)), clock())
        if failed:
            return failed
        record, note = usage.reading(usage_env, clock, fetch)
        if record is None:
            keep_failure(env, clock(), note)
    finally:
        lock.release()
    if record is not None:
        return record, note
    good = newest(clock(), usage.read(usage_path(env)), feed)
    return (good, f"last good reading, as this one failed: {note}") if good else (None, note)
