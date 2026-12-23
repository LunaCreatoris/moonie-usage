# Decisions

The decision register of Moonie-Usage. Newest last.

## D1. The repository root is the plugin and its own marketplace (2026-12-22)

The plugin used to live in a folder of a larger toolbox repository, installed from that repository's marketplace with
a sparse checkout. It now has a repository of its own, which holds only the plugin: `.claude-plugin/plugin.json` and
`.claude-plugin/marketplace.json` sit side by side at the root, and the marketplace lists one plugin, `moonie-usage`,
with source `./`. Install is `claude plugin marketplace add <path-or-git-url>` then
`claude plugin install moonie-usage@moonie-usage`; one `claude plugin validate .` checks both manifests. The history
starts fresh: the old commits stay in the toolbox repository. The repository is local only (no remote), because the
Agent SDK terms forbid offering the reading to others as a product. As the root is the plugin, `CLAUDE.md`, `wiki/`
and `decisions/` are copied into each user's plugin cache along with it: harmless, as Claude Code reads none of them
there. Undoing it means moving the folder back under a
multi-plugin marketplace and restoring `--sparse` in the README and its test. Since D5, the reason given for staying
local is the README's personal-use note rather than the Agent SDK terms.

From 1.0.0 (2026-12-23) the repository is published on GitHub as `LunaCreatoris/moonie-usage`, and the install is
`claude plugin marketplace add LunaCreatoris/moonie-usage` (a local clone's path still works). The local-only stage
above is history: since D5 the reading needs no Agent SDK, and the README's personal-use note asks each user to read
their own usage for themselves rather than keeping the code private. Undoing it means removing the GitHub repository
and the GitHub install lines from the README and the guide.

## D2. Everything renamed to moonie-usage, settings to MOONIE_USAGE_* (2026-12-22)

The plugin is renamed `moonie-usage` (commands `/moonie-usage:usage` and `/moonie-usage:config`), the settings
`LUNA_USAGE_CACHE`, `LUNA_USAGE_STATE_DIR` and `LUNA_USAGE_FILE` become `MOONIE_USAGE_*`, and the default state folder
`luna-usage` becomes `moonie-usage`. There is no fallback reading the old names: a fallback would be code kept forever
for a one-time move, and the changelog's Breaking lines say what to rename. The npm package of the SDK manifest is
renamed `moonie-usage-sdk` to match. `tests/test_marketplace.py` fails if an old name comes back outside the changelog
(which must name them to explain the move), this register and the copied shared rules. Since the change is breaking,
the next version is 1.0.0. The manifest's author and the marketplace's owner are `LunaCreatoris`, the public name the
other Moonie projects use.

## D3. The changelog check accepts the versions released before this repository (2026-12-22)

Versions 0.1.0 to 0.7.2 were released from the toolbox repository and have no tag here. `changelog_check.py` (adapted
from the one of moonie-caldav) already exempts dated sections older than the oldest tag; with no tag at all, it now
accepts every dated section as predating the repository, rather than failing, and the index status must be
`Unreleased`. Once `v1.0.0` is tagged, the usual rules apply: every section from 1.0.0 on needs its tag. Two
additions: the check also holds the version pinned in `plugin.json` (above the latest dated section while
`Unreleased` is open, equal to it otherwise), replacing the old test on the first changelog heading; and a language
folder holding only its `changelog.md` is checked, its status being checked once its `index.md` exists, so that the
French changelog ships before the rest of the French guide. The check runs with the recipes' own Python, with no
Docker, like the rest of the plugin's recipes. The old root `CHANGELOG.md` is replaced by the two guide pages, its
lines rewritten for users and sorted into Breaking, New and Fixed.

## D4. The Moonie mark is pending (2026-12-22)

The guide needs `wiki/guide/mark.svg`, a plain SVG byte copy of the plugin's Moonie mark, which the user provides. It
is not drawn or approximated here. `claude plugin validate` warns about a missing plugin icon (a square PNG of 512 to
2048 px); that warning is accepted, since the marks are SVG only, until the user decides otherwise. The guide has no
`github` key in its front matter: the repository has no public remote. Since 1.0.0 (2026-12-23) it has one, and
the guide's front matter in every language gives `github: https://github.com/LunaCreatoris/moonie-usage` (D1).

The user provided the mark on 2026-12-23; it is committed as given. It includes the Claude logo, which belongs to
Anthropic, so the README and the guide credit it and say it is not covered by the repository's licence.

## D5. The reading runs the user's own claude CLI, not the Agent SDK or the OAuth endpoint (2026-12-22)

The reading used to run `/usage` through the TypeScript Agent SDK, installed by Claude Code when it cached the plugin
(about 300 MB per installed version, and Node.js with npm on the machine). An install that failed or was skipped left
the view at `unknown`. It now runs the claude binary the user already has, found on the `PATH` by `find_claude()` of
`reader.py` (on Windows too; D7 says why not `shutil.which`):
`claude -p /usage --output-format stream-json --verbose --setting-sources "" --strict-mcp-config
--no-session-persistence`, from the plugin's state folder, with a 60 s limit. The stream's assistant line carries the
`usage_report` that the Agent SDK reference documents (`SDKUsageReport`): the SDK is itself a wrapper around this
binary, so the CLI gives the same report with nothing to install. Checked on CLI 2.1.332: three JSON lines, a cost of
0 and no turn, so no model request.

- **Not the OAuth usage endpoint** that some third-party monitors call with the token read from Claude Code's
  credential store: that means reading, and handling, a claude.ai credential, which Anthropic's legal page forbids to
  developers, and an undocumented endpoint. Here the plugin never touches a credential; Claude Code signs in by itself.
- **The extra flags** keep a reading from loading anything of the user's: the state folder as working folder (no
  project settings, CLAUDE.md or hooks), no setting source (no user hooks), no MCP server (faster, nothing started),
  and no session transcript, as the SDK reader had `persistSession: false`.
- **Strict parsing**: a line that is not JSON, a missing or malformed `rate_limits`, a bad percent or reset time, a
  scoped row without a model or surface name, or two rows of the same plan-wide kind fail with the reason, and the
  last good reading stays. A `kind` this version does not know is left out and named in the view, rather than failing
  the reading or being shown under a guessed label. `rate_limits: null` and `limits: null` have their own reasons.
- **Rows in the server's order**, as the SDK reference says to render them: `session`, `weekly_all` and each
  `weekly_scoped` labelled with its scope's display name. `is_active` (the row the server would pick for a
  one-value indicator) is not shown: every row is shown alike. `severity` is not used: the bar keeps its own 70% and
  95% colours.
- **Extra usage** is shown only when `is_enabled`. Its amounts are in the currency's minor units (cents for USD), so
  they are converted only for currencies whose minor unit the plugin knows; any other shows `unknown` rather than a
  guess. `monthly_limit: null` shows "no cap of its own", never "unlimited". `utilization` is not shown: its unit is
  not documented.
- **The plan name is dropped**: the SDK's `accountInfo()` gave it, the stream does not, and asking `claude auth
  status` for it would mean a second process and account details for one label.
- **Tests** never call the real claude: a fake `claude` (a launcher, `claude.cmd` on Windows, running a Python script)
  is written to a temporary folder put alone on the `PATH`.

Undoing it means restoring `sdk/read_usage.mjs`, `package.json`, `package-lock.json`, the `setup` recipe and the Node
tests from the commit before this decision, and the `fetch` of `reader.py`.

## D6. An optional status line is a fallback for the reading, not a source of its own (2026-12-22)

Claude Code passes its status-line command the documented `rate_limits.five_hour` and `rate_limits.seven_day`
(`used_percentage` 0-100, `resets_at` in Unix seconds; each may be absent, and is dropped once it resets).
`statusline.py`, set by the user by hand as their `statusLine` command, writes those two windows, and nothing else of
its input, to `statusline.json` in the state folder with the time it wrote them, and prints `5h 23% · 7d 41%`. The
plugin never edits a setting: the README and the guide show the snippet to add.

The status-line reading is a **fallback only**. The usage view always uses the CLI reading (a young one from the
cache, else a fresh one); a status-line reading is given only when the CLI reading fails and the status-line reading
is newer than the last good CLI reading (`newest()`, which also prefers a reading with numbers). It carries no scoped
row and no extra usage, so letting it stand in for the CLI hid those rows for as long as the status line kept
running; as a fallback, the view shows its two windows only and says its source is the status line, rather than
mixing in older scoped figures. The freshness is the time the status line last ran, not the time of the figures,
which Claude Code updates with each response. It used to stand in for the CLI while it was younger than
`MOONIE_USAGE_CACHE` and held the plan's windows (`covers()`); that hid the scoped rows and the extra usage whenever
the status line ran, and took more code to get right, so it went. Undoing it means deleting `statusline.py` and its
test, and the status-line reading of `reader.current`.

## D7. The CLI child process, the reading lock and the state folder fail safe (2026-12-22)

- **The whole process tree goes on a timeout.** Claude Code starts helpers of its own; killing only the `claude` it
  started left them running, once per timed-out reading. The CLI is started in a new session on POSIX
  (`start_new_session`, killed with `killpg`) and in a new process group on Windows (`CREATE_NEW_PROCESS_GROUP`,
  killed with `taskkill /T /F`). This is the plugin's one OS-specific part, by nature (process groups differ per OS):
  it sits in `TREE_OPTIONS` and `kill_tree()` of `reader.py`, one implementation per OS, and the test of it runs on
  each OS (`taskkill` ships with every Windows). The output goes to temporary files in the state folder rather than
  pipes, so that a helper holding an inherited pipe cannot keep the reader waiting.
- **`claude` is an absolute path, found on the PATH's entries only.** Each entry is made absolute, an empty entry is
  skipped, and the current folder is never searched (Windows' `shutil.which` searches it first): the CLI runs in the
  state folder, where a relative path names nothing, and a `claude` dropped in the current folder must not run.
- **A relative `CLAUDE_CONFIG_DIR` is made absolute** before it names the state folder and before it reaches the
  CLI, which runs in another folder. An absolute one is kept as written, so existing state folders keep their name.
- **The CLI's environment drops `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`, `ANTHROPIC_BASE_URL`, `CLAUDECODE`,
  `CLAUDE_CODE_ENTRYPOINT`, `CLAUDE_CODE_USE_BEDROCK`, `CLAUDE_CODE_USE_VERTEX` and `CLAUDE_CODE_USE_FOUNDRY`**
  (`CHILD_ENV_DROPPED`), in the child only. With a key, a token, another API endpoint or a cloud provider set, the
  CLI signs in with that and `/usage` has no plan to show; the two session markers would have it believe it runs
  nested inside the caller's session.
  `CLAUDE_CODE_OAUTH_TOKEN` stays: it is a claude.ai login, the only one some machines have.
- **The CLI's environment sets `DISABLE_AUTOUPDATER=1`** (`CHILD_ENV_SET`), in the child only, whatever the caller
  had: a reading must not start an update of Claude Code, which would slow it past its time limit or leave an
  update half done when the reading's tree is killed. Harmless if the CLI does not read it.
- **The CLI's output is capped at 16 MiB** (`OUTPUT_CAP_BYTES`), stdout and stderr counted together: their summed
  size is checked every 50 ms while it runs and once more after it exits, and past the cap its tree is killed and the
  reading fails with that reason, so a runaway CLI cannot fill the disk or the memory on either stream. The sum, not
  a cap per stream, so that the bound on the disk is one figure. A `/usage` answer is a few kilobytes.
- **Any exit from the wait kills the CLI's tree.** The CLI runs in a session or group of its own, so the caller's
  Ctrl-C never reaches it: whatever ends the wait (a KeyboardInterrupt, an OSError from reading the output's size,
  any other exception) kills the tree first, if the CLI still runs, or its leftovers (`kill_leftovers`) if it has
  just exited. A KeyboardInterrupt then goes on as it is, never swallowed; an OSError becomes the reading's failure,
  so the last good reading is given.
- **Helpers are killed after a normal exit too, on POSIX only** (`kill_leftovers`): the CLI's session keeps its id
  while any member lives, so `killpg` can only hit the CLI's own helpers. One case is left open, on purpose: the CLI
  has been reaped and left no helper, its id is free, and between the reap and the `killpg` (a few microseconds) the
  system gives that id to a new process that makes itself a group leader (`setsid`, `setpgid`); `killpg` would then
  stop that group. It needs the whole pid range to wrap around within those microseconds. Closing it would mean
  signalling the group while the CLI is a zombie, before it is reaped (`waitid` with `WNOWAIT`), which `Popen`
  does not offer; not worth the code for that window. Not on Windows: once the CLI has exited,
  its process id can be reused at once, and `taskkill /T` would stop an unrelated process; a job object would do it
  safely (ROADMAP). The test of it skips on Windows with that reason.
- **A stop signal or a Ctrl-C kills the CLI's tree too, then ends the reader as that signal would.** Claude Code's
  Bash tool (its time limit, the user's Esc), `kill` and a closed terminal send SIGTERM or SIGHUP; Python's default
  handlers end the reader at once, without the cleanup above, and the CLI, in a session of its own, never gets the
  signal. While the CLI runs, and only then, `stopped_by_signals()` in `reader.py` (a `StopGuard`) sets a handler for
  SIGINT (Ctrl-C, since round 6), SIGTERM, SIGHUP and, on Windows, SIGBREAK (Ctrl-Break), `GUARDED_SIGNALS`.
  **The handler never raises** (round 5): a handler that raised could land anywhere, inside `Popen` before the CLI's
  process was known, inside the cleanup before the kill was sent (a closed terminal sends SIGHUP twice), or inside
  the restore of the handlers, and each left the CLI running or a traceback in `status.py`. Round 6 found that
  Python's own Ctrl-C handler did just that: its KeyboardInterrupt, raised inside `Popen` once the child existed,
  left `Popen` before the process was known, and nothing killed the CLI; so SIGINT is now handled the same way. The
  handler records the first signal and, once the CLI's process is known, kills its tree itself; killing is
  idempotent and never raises, and a process already reaped is never killed (its id may be another process's). A
  signal that came while `Popen` ran is seen right after it returns (`guard.watch`), and the CLI is killed then; one
  that came before `Popen` keeps the CLI from starting. The wait ends because the CLI dies. A second signal during
  the cleanup only records again. Once the run and its cleanup are over, the handlers there were before are put
  back and the recorded signal is delivered again under them (`signal.raise_signal`): by default a stop signal ends
  the process with its conventional status, and Ctrl-C raises KeyboardInterrupt, shown alone (the reading's failure
  the kill caused is not chained to it), so `status.py` ends as a Ctrl-C always did (a traceback, exit by SIGINT).
  A signal set to be ignored (`nohup`, a Ctrl-C ignored in a background job) is left ignored and the reading goes
  on; a previous handler that goes on makes the reading fail with the signal's name (a RuntimeError, which
  `status.py` prints as an unknown reading); a KeyboardInterrupt already on its way goes on as it is.
  - **The swaps of the handlers are safe against a signal.** `__enter__` keeps the handler there was before ahead of
    each swap, and if a signal not swapped yet raises (a Ctrl-C a moment before the guard), it puts back whatever it
    swapped and lets the exception go on; the CLI has not started. `restore()` is one plain loop that gives SIGINT
    back last: a signal still ours only records, so nothing ours can interrupt it, and once SIGINT's own handler is
    back there is nothing left to restore, so a Ctrl-C then finds every handler restored.
  - **What is left of the windows.** A signal before `__enter__` or after `__exit__` meets the handler there was
    before, with no CLI running, as without the guard. Inside `restore()`, a stop signal whose handler was already
    given back and that raises (a program's own SIGTERM handler raising `SystemExit`, not Python's defaults, which
    end the process or record nothing) would stop the loop: the handlers not given back yet, SIGINT's among them,
    stay ours and only record until the program ends, and the guard's own recorded signal is not delivered again.
    It needs such a handler and a signal within the microseconds of the loop, and no CLI can be left running by it:
    the CLI's tree is killed before the restore starts. Python's `KeyboardInterrupt` cannot land there, since SIGINT
    is given back last.

  This is OS integration by nature (each OS has its own signals): one helper, and the only OS difference is which of
  the names the `signal` module has. The end-to-end tests send SIGTERM, SIGHUP, two SIGHUPs 50 ms apart, a stream of
  SIGHUPs and a SIGINT (as a terminal's Ctrl-C) to `status.py` on POSIX and skip on Windows with that reason (a
  console Ctrl-C cannot be sent to one process alone there); the tests of a second signal during the cleanup, of a
  signal or a Ctrl-C while the CLI starts or runs, of the handlers' restore and swap, of an ignored signal and of a
  previous handler that goes on run everywhere. Undoing it means removing `StopGuard` and its call in `run_cli`.
- **`stop()` runs once per process.** A CLI that outlives its kill was stopped by the time limit, then again by the
  cleanup, KILL_WAIT_S more, past `BUDGET_S`; `stop()` now remembers the processes it ran for (a weak set).
- **Waits and time limits use `time.monotonic`.** The CLI's time limit already did; the wait for the reading lock
  (`FileLock.acquire`) used the wall clock, which a clock set back stretched without end. Only the stored dates
  (`written_at`) use the wall clock. `current()` takes the monotonic clock as a parameter so that the tests can
  move it.
- **A reading ends within 110 s, under the Bash tool's two minutes.** A reading queued behind a hung one waited for
  the lock up to the CLI's time limit and then ran a CLI of its own to that limit: 130 s, past the 120 s after which
  the Bash tool stops the command and the agent sees no output. Two measures, both kept:
  - **A budget.** `BUDGET_S` (110 s) bounds the wait plus the run: the lock wait is what is left once the CLI's
    time limit and the kill of its tree are set aside (`LOCK_WAIT_S` = 110 - 60 - 5 = 45 s). A reading still
    running past it gives the last good reading, as before. 10 s of margin cover Python's start and the polling.
  - **A fresh failure is reused.** A failed reading is recorded with its time and reason (`failure.json` in the
    state folder). For the cache window (`MOONIE_USAGE_CACHE`), a reading, before taking the lock and again once it
    has it, gives that failure (the last good reading and the reason) instead of running the CLI again, unless a
    reading was stored since: dated after the failure and not after now, so that a reading dated in the future (a
    clock set back, a corrupted file) does not defeat it. A hung CLI then costs one time limit per cache window,
    not one per agent queued behind it. The budget alone would keep each reading under 120 s, but every agent
    would still run its own hung CLI in turn. A reading ended by Ctrl-C or a stop signal (`Stopped`, raised by
    `StopGuard` when the previous handler goes on) is never recorded: it says nothing of the CLI, and the next
    reading runs it again.
  Undoing it means going back to `LOCK_WAIT_S` = 80 s and removing `keep_failure` and `just_failed`.
- **`ANTHROPIC_BASE_URL` is dropped from the CLI's environment** as well: it redirects the CLI to another server
  (a proxy or another provider), which has no claude.ai plan to report.
- **The PATH search survives odd entries**: an entry starting with `~` is expanded (as a shell does), and an entry
  whose folder cannot be searched (`is_file` raising `PermissionError`) is skipped rather than ending the search.
- **Output files that cannot be made** (a full or read-only folder) fail the reading with the reason, so the last
  good reading is given, like any other failed reading.
- **The last good reading has numbers**: a reading none of whose windows the views would show never wins over an older
  one with real percents; among readings alike, one dated in the past wins over one dated in the future. "Shows" is
  `usage.live()`, the views' own check (a percent from 0 to `MAX_PERCENT`, a reset time to come), called by
  `has_numbers()` rather than copied, so the choice and the views cannot disagree.
- **A CLI that exits 0 with only an error on stderr** reports that error (trimmed, 200 characters), not the login
  hint.
- **Writes that fail do not lose the reading.** A fresh reading that cannot be stored is still given, its note says
  so; the status line still prints its line; a state folder where the lock cannot be made gives the last good
  reading, with the reason.
- **The lock** was a folder with an owner file and a stale takeover; decision D9 replaced it with an OS file lock.
- **Readings are dated when the answer came back**, so "N s old" counts from then, not from when the CLI started.
  A reading dated in the future (clock skew, a corrupted file) is the last good one only when there is no other, and
  its age shows as 0, never negative.

Undoing it means going back to `subprocess.run` with pipes, `shutil.which`, the caller's environment as is, and an
unbounded output.

## D8. Odd values in a report, the status line or the cache never take a view down (2026-12-22)

- **The stream is split on `"\n"` only** (a trailing `"\r"` dropped): JSON leaves U+2028, U+2029 and U+0085 raw in
  strings, and `str.splitlines()` broke a line on them. Two `usage_report` lines are a shape error, not a silent
  choice of one.
- **Malformed stays strict, implausible is shown as unknown.** A percent that is not a number from 0 up, or a reset
  time that is not an ISO 8601 time with its zone, still fails the reading. A well-formed row out of range (a percent
  above `MAX_PERCENT`, 10 000, or a reset time past `MAX_RESET_EPOCH`, 3000-12-30, the last day Windows can show in
  local time) is kept as unknown, with its reason in `rejected`, which both views print; the other rows stay. The
  status line does the same, so a reset time sent in milliseconds is named rather than shown, and a reading holding
  only such windows is still written, so the views say why. `-0.0` is stored and shown as `0`.
- **The views check the cache again** (`usage.live`): a cached NaN, Infinity, out-of-range percent or reset time shows
  as unknown rather than raising. A status-line reading whose windows have reset is never the fallback over one with
  numbers.
- **Names are put on one line and escaped.** A scope's display name and an unknown kind have their control, format
  and line-separator characters turned to spaces (`usage.clean`), and the markdown view escapes the characters that
  mean something inside a line (backslash, backtick, `*`, `[`, `]`, `<`, `>`, `|`, `~`, `&`, and `_` outside a word).
- **Notes that quote the server are cleaned too.** A bad `resets_at` (40 characters) and an error result's text
  (200) are put on one line where they are quoted; the plain view puts every note on one line, and the markdown view
  escapes it like a name, so the backticks of the plugin's own notes now show as themselves.
- **An unknown kind that cleans to nothing** (only invisible characters) is named by its escaped form
  (`ascii()`, so `'\u200b'`), or `unnamed` when empty, never by an empty name.
- **The reading's cost is type-checked.** `total_cost_usd` should be 0 (a local command). A finite non-zero number is
  named in at most 6 significant digits (`:g`); anything else (a string, an object, a boolean, NaN, a number too big
  for a float) is said to be "not a number", never quoted, so the note stays within the D8 limits.
- **An ampersand is escaped too** in the markdown view (`\&`), since CommonMark decodes entity references in text: a
  name `AT&amp;T` now shows as itself, not as `AT&T`.
- **Reset times are rewritten before parsing** into the one form Python 3.10's `fromisoformat()` reads: fractional
  seconds in 6 digits, `Z` and `+HHMM` or `+HH` as `+HH:MM`, ASCII digits only. A fraction is taken only after the
  seconds: one after the minutes or the hours (`14:00.5Z`) is refused, as Python 3.11 reads it as seconds and 3.10 not
  at all.

Undoing it means `splitlines()`, the bare `fromisoformat()`, and the views' former trust in the cache.

## D9. The reading lock is an OS file lock, released by the kernel when its holder dies (2026-12-22)

- **What.** One process at a time runs the CLI: `file_lock.FileLock` takes an exclusive advisory lock on
  `usage.lock` in the state folder, polled without blocking every `LOCK_PAUSE_S` up to `LOCK_WAIT_S`: 45 s, what
  `BUDGET_S` (110 s) leaves once the CLI's 60 s time limit and the 5 s kill of its tree are set aside (D7).
  `fcntl.flock` (`LOCK_EX | LOCK_NB`) on POSIX, `msvcrt.locking` (`LK_NBLCK` on byte 0) on Windows.
- **Why.** The folder lock of D5 and D7 had to guess when a holder had died (its age, a clock that went back, a
  corrupt owner file) and to take the lock over, and every round of breakers found a new race in that takeover: two
  holders at once, or a lock left held by nobody. An OS lock belongs to the open file, so the kernel releases it the
  moment its holder exits, even on SIGKILL: no stale lock, no takeover, nothing to race. The lock file is never
  removed (removing it under a holder would let a third process lock a new file), and its content and date mean
  nothing.
- **The OS exception.** Locking a file is OS-specific by nature: `file_lock.py` holds the one implementation per OS
  behind `try_acquire`, `acquire`, `release` and a context manager; nothing else checks the OS. The tests take the
  lock from real concurrent processes, kill a holder (`Popen.kill`: SIGKILL on POSIX, TerminateProcess on Windows),
  and run on every OS. Windows may free a dead holder's lock a moment after its exit, so the test polls for up to
  5 s.
- **Why it is safe here.** Advisory locks are unreliable on network shares, but the state folder is the platform's
  local user cache (`MOONIE_USAGE_STATE_DIR` can move it; that is the user's call). The lock file descriptor is not
  inheritable (PEP 446), so a helper the CLI leaves behind never holds it.
- **What a broken lock file does.** One that cannot be opened or locked (a folder in its place, no permission, a
  full disk) gives the reason at once, with the last good reading, on every reading; nothing waits on it.
- **No migration of the folder lock.** The folder lock was never released, so nothing removes its `reading.lock`
  folders (no migrations before the first release).
- **After waiting**, the last good reading is chosen with the time read again, so a reading stored during the wait
  does not count as one from the future.

Undoing it means going back to the folder lock with its owner file and stale takeover of D7.

## D10. GitHub Actions mirror `just ci`, with the pinned Claude Code CLI installed for validate (2026-12-23)

- **What.** `.github/workflows/ci.yml` runs `just ci` on each push to `main`, each pull request, and when the release
  workflow calls it, on `ubuntu-24.04-arm` (the CPU architecture of the Mac the code is written on). It installs only
  what the recipes call: just 1.58.0, Python 3.13.14 with the pinned pytest and ruff (`just setup-test`), Node.js
  24.24.0, and `@anthropic-ai/claude-code@2.1.332` from npm, the version the README says the plugin is tested with.
  `.github/workflows/release.yml`, on a `vX.Y.Z` tag, checks that the tag's commit is on `main` and that the version
  equals `.claude-plugin/plugin.json`'s, runs the gate, refuses a tag that already has a release, then opens the
  release with `gh release create --verify-tag`: notes and links only (the site guide, the repository guide, the
  changelog section, the README's install), no image and no file, as users install the plugin from the repository.
  Actions are pinned by full commit, every job gets the least permissions, checkouts keep no credential and fetch the
  whole history (the changelog check needs the tags), and the only job that can write runs no repository code.
- **Why the CLI is installed.** `just validate` runs `claude plugin validate` and skips, with a reason, when `claude`
  is not on the PATH, which suits a workstation without the CLI but would let the hosted gate pass with one check
  missing. The CLI only reads the two manifests there: it needs no login and no secret, and the tests still use
  their fake `claude`, never the real one. `MOONIE_USAGE_VALIDATE_REQUIRED=1`, set by the workflow, turns the skip
  into a failure, so a broken install cannot hide behind it. Node.js and npm exist only on the runner: the plugin
  itself still installs nothing. Auto-update and non-essential traffic are turned off for the gate's run.
- **Bumping the CLI.** The version lives in `ci.yml`'s `CLAUDE_CODE_VERSION` and in the README's Install section;
  both change together, after the plugin is tested with the new version.

Undoing it means deleting `.github/workflows/`, the `MOONIE_USAGE_VALIDATE_REQUIRED` branch of `tasks.validate`
with its tests, and the README's paragraph on the hosted CI.
