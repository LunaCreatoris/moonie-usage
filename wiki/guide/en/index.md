---
title: Moonie-Usage
description: Moonie-Usage lets Claude Code, and the agents it starts, read your plan's usage without spending a token.
status: Version 1.0.0
github: https://github.com/LunaCreatoris/moonie-usage
order: 50
---

## What Moonie-Usage does {#what-usage-does}

Moonie-Usage is a plugin for Claude Code. It shows how much of your plan you have used: the weekly window, the
five-hour window when your plan has one, and each weekly limit kept for one model or surface, each with its reset
time. Claude, and any agent it starts, can read it too, so a long piece of work can check the usage before it starts
something heavy.

- **Reader only**: it has no hooks. It never denies, warns, stops or slows anything down; what to do with the
  reading is up to you, or to the instructions you give Claude.
- **No token spent**: the reading runs Claude Code's own `/usage` command, a local command that makes no model
  request.
- **No credential handled**: it runs your own Claude Code, signed in as you already are, and never reads, copies or
  stores a password or a token.
- **Nothing of yours loaded**: the reading runs Claude Code without your projects, hooks, MCP servers or saved
  sessions, ignores an API key or another provider set in your environment, and never starts an update of Claude
  Code.

## Install {#install}

You need Claude Code 2.1.332 or later, signed in with your claude.ai account and found as `claude` by your terminal,
and Python 3.10 or later. Nothing else is installed: no Node.js, no npm, no SDK.

1. Add the plugin's marketplace from GitHub:
   `claude plugin marketplace add LunaCreatoris/moonie-usage`
   (the path of a local clone's folder works in place of `LunaCreatoris/moonie-usage` too)
2. Install the plugin: `claude plugin install moonie-usage@moonie-usage`

To update: `claude plugin marketplace update moonie-usage`, then `claude plugin update moonie-usage@moonie-usage`.
To turn it off: `claude plugin disable moonie-usage@moonie-usage`.

Using a version before 1.0.0, when the plugin had another name? The
[changelog](changelog.md#v1-0-0-breaking) says how to move to this one.

## Reading the usage {#reading}

Type `/moonie-usage:usage`, or ask Claude to read the usage. The view shows a progress bar and the reset time, in
your local time, for each limit of your plan, in the order Claude Code gives them:

- the five-hour window, when your plan has one;
- the week;
- each weekly limit kept for one model or surface, named after it, such as `Week (Fable)`;
- your extra usage, when it is turned on.

The last line says where the reading comes from: `/usage`, or the status line (see below). A bar turns yellow at 70%
and red at 95%. That is only a colour: nothing is blocked.

- A reading younger than a minute is reused, so several agents asking in a row only read once. An older one is
  renewed first, which takes a few seconds.
- When a renewal fails, the view gives the last good reading, with its age and the reason: the last `/usage`
  reading, or the status line's figures when you use it and they are newer (see below). With none, it says `unknown`
  and why: for instance Claude Code cannot be found, gives no answer within a minute, or is not signed in with a
  claude.ai account that shows the plan.
- A failed renewal is not tried again for a minute: in that time the view gives the last good reading and the reason
  at once, so a Claude Code that hangs is only waited for once.
- If Claude Code ever reports the usage in a form this version does not expect, the view says so rather than showing
  a wrong figure.
- With a Python older than 3.10, the view says `unknown` with that reason rather than failing.

### Language {#language}

`/moonie-usage:config --lang=fr` shows the view in French. Any of the 24 languages offered works, by its locale
(such as `zh_TW`) or its short name (such as `fr`). `/moonie-usage:config` alone shows the current choice. Only you
can run this command: Claude does not run it by itself.

### Status line (optional fallback) {#status-line}

Optionally, the plugin can also be your Claude Code status line. It then shows a short line such as `5h 23% · 7d 41%`
under your prompt. It is not a second source: the usage view still reads `/usage` (or reuses its reading of the last
minute), and uses the status line's figures only as a fallback: when a `/usage` reading fails and those figures are
newer than the last good one. The status line carries no model or surface limit and no extra usage: the view shows those
only from a `/usage` reading.

The plugin never changes your settings. To turn this on, add these lines yourself to the `settings.json` of your
Claude Code configuration, with the folder where you cloned the plugin (on Windows, write `py -3` in place of
`python3`). They replace any status line you already have:

```json
{
  "statusLine": {
    "type": "command",
    "command": "python3 \"<clone>/statusline.py\""
  }
}
```

## Settings {#settings}

Environment variables, for instance in the `env` block of your Claude Code settings:

| Variable | Default | Meaning |
|---|---|---|
| `MOONIE_USAGE_CACHE` | `60` | seconds a reading is reused before it is renewed |
| `MOONIE_USAGE_STATE_DIR` | the platform's user cache folder, then `moonie-usage` | where the plugin keeps its readings and options, in one subfolder per Claude Code configuration folder |
| `MOONIE_USAGE_FILE` | `usage.json` in the state folder | the cached reading |

## Personal use only {#personal-use}

Moonie-Usage runs your own, unmodified Claude Code, signed in with your own account, and reads the usage report and
status-line figures that Anthropic documents. It makes no model request and never handles a password or a token.

Anthropic's [legal and compliance page](https://code.claude.com/docs/en/legal-and-compliance) does not allow
developers to offer claude.ai sign-in in their own applications or to handle claude.ai credentials, and adds: "Nor
does it prevent an end user from signing in to the unmodified Claude Code binary with their own Claude subscription".
No Anthropic text speaks of read-only usage monitors like this one. Use it for yourself, and do not offer it to others
as a product feature.

## Good to know {#good-to-know}

- The plugin's version is pinned: `claude plugin update` only brings a new version once its number changes.
- What changed in each version, and what to do when you update: [Changelog](changelog.md).

## Credits {#credits}

The Moonie-Usage mark includes the Claude logo, a trademark of Anthropic, PBC, used only to show which tool the plugin
works with; it is not covered by the plugin's licence. Moonie-Usage is an independent project, not affiliated with or
endorsed by Anthropic. "Claude" and "Claude Code" are trademarks of Anthropic, PBC.
