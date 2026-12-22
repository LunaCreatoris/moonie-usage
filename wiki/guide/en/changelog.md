---
title: Changelog
description: What each version of Moonie-Usage brings, and what to do when you update.
order: 2
---

Every version, newest first. Before you update, read the "Breaking" part of each version you go past: it says exactly
what to do. Versions before 1.0.0 shipped under the plugin's former name, `usage-plugin`, so their lines use the
command and setting names of that time.

## Unreleased {#unreleased}

### Breaking {#unreleased-breaking}

- **The plugin is renamed Moonie-Usage and has its own marketplace.** To move to it: uninstall the old plugin
  (`claude plugin uninstall usage-plugin@lunas-toolbox`), add the new marketplace
  (`claude plugin marketplace add <path-or-git-url>`, a clone of the repository or its git URL), then install
  `claude plugin install moonie-usage@moonie-usage`. You can remove the old marketplace once nothing else uses it.
- **The commands are now `/moonie-usage:usage` and `/moonie-usage:config`**, in place of `/usage-plugin:usage` and
  `/usage-plugin:config`. Update any prompt, skill or note that names the old ones.
- **The settings are now `MOONIE_USAGE_CACHE`, `MOONIE_USAGE_STATE_DIR` and `MOONIE_USAGE_FILE`.** Rename any
  `LUNA_USAGE_*` variable in your Claude Code settings: the old names are no longer read.
- **The default state folder is now `moonie-usage`** in the platform's user cache, in place of `luna-usage`. The first
  reading after the update renews the usage, and your language choice is back to English: set it again with
  `/moonie-usage:config --lang=<locale>`. The old `luna-usage` folder can be deleted.

### New {#unreleased-new}

- **The reading no longer needs Node.js, npm or the Agent SDK**: it runs your own Claude Code, so the plugin
  installs nothing more and takes a few seconds to read. You can uninstall Node.js if nothing else uses it. The view
  no longer shows your plan's name, which this way of reading does not give.
- **Weekly limits kept for one model or surface are shown**, each named after its model or surface, along with your
  extra usage when it is turned on.
- **The plugin can be your status line**: it shows a short usage line under your prompt, and the usage view falls
  back on those figures when a reading fails and they are newer. Add it by hand to your settings, as the guide shows.
- The view says where its reading comes from: `/usage` or the status line.

### Fixed {#unreleased-fixed}

- A usage report in a form the plugin does not expect is reported as such, rather than read as a wrong figure.

## 0.7.2 - 2026-11-19 {#v0-7-2}

### Fixed {#v0-7-2-fixed}

- The plugin no longer carries a second copy of its reader: the reading is the same, with less to install and update.

## 0.7.1 - 2026-11-18 {#v0-7-1}

### Fixed {#v0-7-1-fixed}

- `/usage-plugin:usage` runs on Python 3.10 or later, rather than refusing anything below 3.13: the `python3` Claude
  Code finds may be older.

## 0.7.0 - 2026-11-18 {#v0-7-0}

### Breaking {#v0-7-0-breaking}

- **The usage gate is removed: the plugin now only reads the usage.** It has no hooks any more, so nothing is denied,
  warned or wrapped up, and there are no sessions, session limits, rush, auto-rush, debt or bypass. Nothing to do,
  but `LUNA_USAGE_SESSION_LIMIT`, `LUNA_USAGE_SESSION_ANCHORS`, `LUNA_USAGE_CAUTION`, `LUNA_USAGE_STOP`,
  `LUNA_USAGE_WEEKLY_STOP`, `LUNA_USAGE_WEEKLY_MAX_AGE` and `LUNA_USAGE_BYPASS` are no longer read and can be dropped
  from your settings, and the state folder's `limit.json`, `session-anchor.json`, `weekly-problem.json`,
  `advanced-sessions.json` and `marks/` can be deleted.

### New {#v0-7-0-new}

- `/usage-plugin:usage` shows the plan, the weekly window and the five-hour one when the plan has one, and Claude or
  an agent can run it to read the usage.
- `/usage-plugin:usage` renews a reading older than `LUNA_USAGE_CACHE` seconds itself, and gives the last good
  reading, with its age and the reason, when a renewal fails.

## 0.6.3 - 2026-11-10 {#v0-6-3}

### New {#v0-6-3-new}

- The usage views name the plan, such as `Claude Ultra`, as the Agent SDK reports it, at no cost.

## 0.6.2 - 2026-11-09 {#v0-6-2}

### New {#v0-6-2-new}

- `/usage-plugin:disallow-auto-rush` turns auto-rush off for a chat, keeping the advances it took and their debt.

## 0.6.1 - 2026-11-04 {#v0-6-1}

### New {#v0-6-1-new}

- During the first session after the plugin is activated, the status view warns that this session counts from then
  on.

## 0.6.0 - 2026-11-04 {#v0-6-0}

### Breaking {#v0-6-0-breaking}

- **`LUNA_USAGE_SESSION_LIMIT` is now in points of the week**, and accepts a fraction: set it again if you use it.
- **`LUNA_USAGE_SESSION_FALLBACK`, `LUNA_USAGE_WEEK_TOKENS` and `LUNA_USAGE_SESSION_SCOPE` are removed**, with the
  token count from local transcripts and the per-repository counts: drop them from your settings. With no trusted
  reading the state is `unknown`, and no rush can be taken.
- **A stored limit or list of advanced sessions in tokens is ignored**, which drops any debt in tokens once. The old
  `session.json`, `scan.json`, `week.json`, `week-scan.json` and `closed-sessions.json` in the state folder are no
  longer read and can be deleted.

### New {#v0-6-0-new}

- The gate takes the plan's weekly percent as its input rather than tokens counted from local transcripts: limits,
  spending, debt and every view are in points of the week, such as `3.2 / 7.5 pts`. A session may overshoot slightly,
  since a change is only seen when the reading moves, and the next limit corrects it.

### Fixed {#v0-6-0-fixed}

- A `/usage` answer with no usable window no longer replaces the last good reading, which stays valid up to
  `LUNA_USAGE_WEEKLY_MAX_AGE`; the problem is recorded, so an `unknown` state says why.

## 0.5.0 - 2026-11-04 {#v0-5-0}

### New {#v0-5-0-new}

- `/usage-plugin:config --lang=<locale>` shows `/usage-plugin:usage` in any of 24 locales, with no agent translating
  it.

## 0.4.0 - 2026-11-04 {#v0-4-0}

### New {#v0-4-0-new}

- `/usage-plugin:usage` shows a short markdown view: colored progress bars for the session and the week, and an
  estimate of the tokens left per session until the weekly reset. The per-repository counts and diagnostics stay in
  `just status`.

## 0.3.0 - 2026-11-02 {#v0-3-0}

### Fixed {#v0-3-0-fixed}

- After a refused or failed rush, Claude says rush is off and finishes cleanly with a resume note, rather than going
  on as if it had worked.
- A main chat at a stop that a rush could lift is asked the rush question after a tool and at a prompt too, not only
  when an agent start is denied.
- A manual rush whose one advance is not enough says the chat is still at its stop and how many more advances it
  needs.
- Auto-rush that cannot take its advance says so in the stop's message, rather than staying silently stopped, and an
  active chat keeps its auto-rush for as long as it runs: only 7 days with no activity forget it.
- A scheduled task, or a message from another session, cannot grant auto-rush.
- Hand-damaged or hand-written state (an impossibly long number, Infinity, a missing field) is thrown away and worked
  out again, rather than opening the gate.
- A configuration folder or a chat id that is not valid UTF-8 no longer makes every check fail open.
- A rush lock left by an interrupted check is taken over after 15 seconds rather than 200.
- A made-up chat id, or a failed write, can no longer charge a debt with no advance behind it, and an advance taken
  at the same moment can no longer erase an auto-rush grant.
- A session that went by with no limit set repays its share in order, so the same spending gives the same next limit.
- A weekly reset that moves by 12 hours or less keeps the rush debt, and a reset that moves earlier during a rushed
  session no longer forgives that session's debt.
- A change in the transcript format is judged per file, so short new chats no longer add up to a false `unknown`.

## 0.2.0 - 2026-11-02 {#v0-2-0}

### Breaking {#v0-2-0-breaking}

- **Two `CLAUDE_CONFIG_DIR` folders now keep their own state.** The state moves to a subfolder, so the first reading
  computes the limit again; the old files can be deleted.

### New {#v0-2-0-new}

- Rush mode: at the session's stop, the main chat asks whether to take an advance on the next 12-hour session, repaid
  by the next sessions. `/usage-plugin:allow-auto-rush` lets a chat take advances without asking until it ends. The
  weekly stop always wins.
- From this version on, every change that ships raises the version: with a pinned version, `claude plugin update`
  ignores new changes until the version string moves.

### Fixed {#v0-2-0-fixed}

- A `#usage-bypass` that cannot be stored says so and that the gate stays on, rather than announcing a bypass.
- A reading that crosses a session boundary no longer replaces the new session's frozen limit, and only a recent
  weekly reading can freeze a session limit.
- A weekly reset that jitters by under a minute no longer halves the limit.
- A counted rate below a tenth of the default is not believed: the default is used, and the status says why.
- Damaged, rewritten, vanished or oversized transcript data no longer opens the gate or loses the count: it is read
  again, or reads as `unknown` rather than 0.
- Under the `repo` scope, a repository's count includes its subfolders and worktrees, whatever folder inside it you
  work from.
- Refreshes after each tool no longer pile up: one reads the transcripts, and the others use its result.

## 0.1.0 - 2026-11-02 {#v0-1-0}

### New {#v0-1-0-new}

- First version, installed from its repository's marketplace.
- `/usage-plugin:usage` and `just status` print the state, the session's tokens, the weekly window, the reading's
  age and the per-repository tokens.
- A usage gate: new agents are denied at 95% of the session limit or of the weekly window, with a warning at 70% and
  when the state is unknown; running agents are told once to wrap up at a stop. `#usage-bypass` and
  `LUNA_USAGE_BYPASS=1` open the gate.
- 12-hour sessions aligned on the weekly reset, so that a week is exactly 14 sessions and the last one ends at the
  reset. To start sessions at fixed local hours instead, set `LUNA_USAGE_SESSION_ANCHORS`, such as `0,12`.
- A session limit that adjusts itself to what is left of the week, or a fixed one with `LUNA_USAGE_SESSION_LIMIT`.
  `LUNA_USAGE_SESSION_FALLBACK` sets the limit used while the adjusted one cannot be worked out, and
  `LUNA_USAGE_WEEK_TOKENS` the tokens of a whole week, used while the local count cannot measure it.
- The tokens spent since the start of the weekly window are counted too, over every repository.
- At a stop, a message to the orchestrator is warned rather than denied, so a wrap-up report or a resume note still
  reaches it.
