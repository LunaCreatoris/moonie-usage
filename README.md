# Moonie-Usage

A Claude Code plugin that lets Claude and its agents read your plan's usage: the weekly window, the five-hour one when
the plan has one, and each model-scoped weekly limit. It only reads: it has no hooks, and denies, warns or stops
nothing.

Personal use only: see [below](#personal-use-only).

**Guide**: the user guide is on the site, in [English](https://moonie.lunacreatoris.fr/en/guides/usage/) and in
[French](https://moonie.lunacreatoris.fr/fr/guides/usage/), and in this repository's wiki, in
[English](wiki/guide/en/index.md) and in [French](wiki/guide/fr/index.md). This README is the technical reference.

## Install

Needs Claude Code 2.1.332 or later (the version it is tested with), on the `PATH` as `claude` and signed in with a
claude.ai login, and Python 3.10 or later. Nothing else is installed: no Node.js, no npm, no SDK. The development
recipes need Python 3.13.

This repository, [LunaCreatoris/moonie-usage](https://github.com/LunaCreatoris/moonie-usage) on GitHub, is both the
plugin and its own marketplace. Add it from GitHub, then install the plugin:

```text
claude plugin marketplace add LunaCreatoris/moonie-usage
claude plugin install moonie-usage@moonie-usage
```

The path of a local clone's folder works in place of `LunaCreatoris/moonie-usage` too.

Update:

```text
claude plugin marketplace update moonie-usage
claude plugin update moonie-usage@moonie-usage
```

To turn it off: `claude plugin disable moonie-usage@moonie-usage`.

## Reading the usage

`/moonie-usage:usage` shows a short view: a progress bar and the reset time (local time) for each limit the plan
reports, in the order Claude Code gives them: the five-hour window when the plan has one, the week, and each weekly
limit scoped to a model or a surface, named after it (such as `Week (Fable)`). Extra usage is shown when it is turned
on. The last line names the source of the reading. A bar turns yellow at 70% and red at 95%; that is display only.
The skill can be invoked by Claude, so you can ask Claude, or an agent, to read the usage itself.

- A reading younger than `MOONIE_USAGE_CACHE` seconds is reused, so agents asking in a row run the CLI once. An older
  one is renewed first, which takes a few seconds.
- Only one process runs the CLI at a time: the others wait for its reading.
- When a renewal fails, the last good reading is given, with its age and the reason: the last `/usage` reading, or
  the status line's figures when you use the [status line](#status-line-optional-fallback) and they are newer. With
  none, the view says `unknown` and why: `claude` not on the `PATH`, no answer within 60 s, an error exit, or no usage
  report (the login must be a claude.ai one that shows the plan, not an API key, a setup-token or usage-based
  billing).
- A failed renewal is remembered for `MOONIE_USAGE_CACHE` seconds: readings in that window give the last good
  reading and that failure's reason rather than running the CLI again, so a hung CLI is waited for once, not once per
  agent.
- A report of a shape this version does not expect fails with its reason rather than showing a wrong number; a limit
  kind it does not know is left out and named.

`/moonie-usage:config --lang=fr` shows the short view in another language, with no agent translating it: any of the
24 locales in `status_text.py`, or its short name. `/moonie-usage:config` alone shows the current choice. Only you can
run it: Claude cannot invoke it.

In a clone, `just status` prints the same reading as plain lines, in English:

```text
five-hour: none on this plan
seven-day: 28%, resets 2026-11-20 21:59 (local time)
seven-day (Fable): 0%, resets 2026-11-20 21:59 (local time)
reading: cached, 12 s old, from claude /usage
```

## Status line (optional fallback)

Claude Code passes its status-line command the five-hour and weekly windows of the plan (`rate_limits`). The plugin's
`statusline.py` can be that command: it prints a short line such as `5h 23% · 7d 41%`, and keeps those two windows
in the plugin's state folder. It is not a source of its own, only a fallback: the view always reads `/usage` (or
reuses its recent reading), and uses the status-line figures only when a `/usage` reading fails and they are newer
than the last good one, and then names the status line as its source. They carry no model-scoped limit and no extra
usage, so only a `/usage` reading shows those.

The plugin never edits your settings. To use it, add this by hand to your Claude Code settings
(`settings.json` in your Claude Code configuration folder), with the path of a clone of this repository: the installed
plugin's folder changes with each version. On Windows, write `py -3` in place of `python3`. It replaces any status
line you already have:

```json
{
  "statusLine": {
    "type": "command",
    "command": "python3 \"<clone>/statusline.py\""
  }
}
```

## Settings

Environment variables, for instance in the `env` block of your Claude Code settings:

| Variable | Default | Meaning |
|---|---|---|
| `MOONIE_USAGE_CACHE` | `60` | seconds a reading is reused before it is renewed |
| `MOONIE_USAGE_STATE_DIR` | platform user cache, `moonie-usage` | where the plugin keeps its readings and options, in one subfolder per `CLAUDE_CONFIG_DIR` |
| `MOONIE_USAGE_FILE` | `usage.json` in the state folder | the cached reading |

## Older Python

The skill runs `python3`, or `py -3` on Windows. Below Python 3.10, which may be the `python3` an IDE finds, the view
reports `unknown` with that reason rather than failing.

## How it reads the usage

The reading runs your own, unmodified Claude Code binary, the `claude` found on the `PATH`, with your own login:

```text
claude -p /usage --output-format stream-json --verbose --setting-sources "" --strict-mcp-config --no-session-persistence
```

It runs from the plugin's state folder, with no setting source and no MCP server, so no project, hook or server of
yours loads, and no session is saved. `/usage` is a local command: no model request is made and no token is spent.
The plugin does not use the Agent SDK: it reads the structured `usage_report` that Claude Code attaches to the
`/usage` answer, the same report the Agent SDK reference documents (`SDKUsageReport`), and, with the optional status
line fallback, the documented `rate_limits` fields of the status line. It never reads, copies or stores a credential:
Claude Code signs in by itself.

For that one run only, never in your own environment, the plugin drops the variables that would make Claude Code sign
in with something other than your claude.ai login, send its requests elsewhere, or believe it runs inside another
session (`ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`, `ANTHROPIC_BASE_URL`, `CLAUDECODE`, `CLAUDE_CODE_ENTRYPOINT`,
`CLAUDE_CODE_USE_BEDROCK`, `CLAUDE_CODE_USE_VERTEX`, `CLAUDE_CODE_USE_FOUNDRY`), and sets `DISABLE_AUTOUPDATER=1` so
that a reading never starts an update of Claude Code. A reading that runs past 60 s is stopped, with every process
Claude Code started for it.

## Personal use only

Anthropic's [legal and compliance page](https://code.claude.com/docs/en/legal-and-compliance) does not allow third-party
developers to offer claude.ai login in their own applications, to route requests through plan credentials on behalf
of their users, or to collect, store or intermediate claude.ai credentials. It adds: "Nor does it prevent an end user
from signing in to the unmodified Claude Code binary with their own Claude subscription". This plugin stays on that
side: it runs the unmodified binary, signed in by you through Anthropic's own flow, to read your own usage, for
yourself. It makes no model request and handles no credential.

No Anthropic text addresses read-only usage monitors like this one explicitly. Use it for yourself, and do not offer
it to others as a product feature.

## Develop

`just` lists the recipes: `just status`, `just setup-test` (pytest, ruff), `just test`, `just lint`,
`just changelog-check`, `just validate`, `just ci`. The tests never call the real `claude`: a fake one stands in.

On GitHub, `.github/workflows/ci.yml` runs `just ci` on each push to `main` and each pull request, on linux/arm64,
with Python 3.13 and the Claude Code CLI 2.1.332 installed for `just validate`; there
`MOONIE_USAGE_VALIDATE_REQUIRED=1` makes `just validate` fail instead of skip when `claude` is missing. A `vX.Y.Z`
tag on `main` whose version is `plugin.json`'s runs that gate, then `.github/workflows/release.yml` opens the
GitHub release.

**Every change that ships bumps `version`** in `.claude-plugin/plugin.json` and gets its line in the guide's
changelog ([English](wiki/guide/en/changelog.md), [French](wiki/guide/fr/changelog.md)): `just changelog-check`
checks that the pinned version is above the last released one while the `Unreleased` section is open. The version is
pinned, so `claude plugin update` says "already at the latest version" and changes nothing until the string changes,
however many commits were pushed.

## Origin and licence

Moonie-Usage started as a plugin of a larger toolbox repository, and lives on its own since version 1.0.0. Licensed
under the GNU Affero General Public License v3.0 only (`AGPL-3.0-only`), see [LICENSE](LICENSE). History: the
[changelog](wiki/guide/en/changelog.md). Guide: [wiki](wiki/index.md).

## Credits

The guide's mark ([wiki/guide/mark.svg](wiki/guide/mark.svg)) includes the Claude logo, a trademark of Anthropic, PBC,
used only to show which tool the plugin works with. The logo is not covered by this repository's licence:
`AGPL-3.0-only` covers the code and the documentation. Moonie-Usage is an independent project, not affiliated with or
endorsed by Anthropic. "Claude" and "Claude Code" are trademarks of Anthropic, PBC.
