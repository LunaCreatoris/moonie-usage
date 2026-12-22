# Moonie-Usage

A Claude Code plugin that lets Claude and its agents read your plan's usage: the weekly window, and the five-hour one
when the plan has one. It only reads: it has no hooks, and denies, warns or stops nothing.

Personal use only: see [below](#personal-use-only).

## Install

Needs Claude Code 2.1.295 or later and Python 3.10 or later, plus Node.js with npm for the reading. The development
recipes need Python 3.13.

This repository is both the plugin and its own marketplace. Add it from a clone (its folder) or from a git URL,
then install the plugin:

```text
claude plugin marketplace add <path-or-git-url>
claude plugin install moonie-usage@moonie-usage
```

Update:

```text
claude plugin marketplace update moonie-usage
claude plugin update moonie-usage@moonie-usage
```

Claude Code installs the Agent SDK when it caches the plugin (`npm`, no install scripts, 60 s at most; about 300 MB
per installed version). If that fails, the reading says `unknown` with that reason.

To turn it off: `claude plugin disable moonie-usage@moonie-usage`.

## Reading the usage

`/moonie-usage:usage` shows a short view: the plan's name, such as `Claude Ultra`, then a progress bar and the reset
time for the week, and for the five-hour window when the plan has one. A bar turns yellow at 70% and red at 95%; that
is display only. The skill can be invoked by Claude, so you can ask Claude, or an agent, to read the usage itself.

- A reading younger than `MOONIE_USAGE_CACHE` seconds is reused, so agents asking in a row start the SDK once. An older
  one is renewed first, which can take a minute the first time.
- Only one process runs the SDK at a time: the others wait for its reading.
- When a renewal fails, the last good reading is given, with its age and the reason. With none, the view says
  `unknown` and why.

`/moonie-usage:config --lang=fr` shows the short view in another language, with no agent translating it: any of the
24 locales in `status_text.py`, or its short name.

In a clone, `just status` prints the same reading as plain lines, in English:

```text
plan: Claude Ultra
five-hour: none on this plan
seven-day: 28%, resets 2026-11-20 21:59 (local time)
reading: cached, 12 s old
```

## Settings

Environment variables, for instance in the `env` block of your Claude Code settings:

| Variable | Default | Meaning |
|---|---|---|
| `MOONIE_USAGE_CACHE` | `60` | seconds a reading is reused before it is renewed |
| `MOONIE_USAGE_STATE_DIR` | platform user cache, `moonie-usage` | where the plugin keeps its reading and options, in one subfolder per `CLAUDE_CONFIG_DIR` |
| `MOONIE_USAGE_FILE` | `usage.json` in the state folder | the cached reading |

## Older Python

The skill runs `python3`, or `py -3` on Windows. Below Python 3.10, which may be the `python3` an IDE finds, the view
reports `unknown` with that reason rather than failing.

## How it reads the usage

The reading runs Claude Code's `/usage` command through the official Claude Agent SDK (TypeScript, pinned exactly in
`package.json`). `/usage` is a local command: no model request is made and no token is spent. The SDK uses the login
Claude Code already has: nothing here reads, copies or stores a credential.

## Personal use only

The Agent SDK documentation says: "Unless previously approved, Anthropic does not allow third party developers to
offer claude.ai login or rate limits for their products, including agents built on the Claude Agent SDK"
([Agent SDK overview](https://code.claude.com/docs/en/agent-sdk/overview.md)). This plugin reads your own usage, for
yourself. Do not offer it to others as a product feature.

## Develop

`just` lists the recipes: `just setup` (the SDK), `just setup-test` (pytest, ruff), `just test`, `just lint`,
`just changelog-check`, `just validate`, `just ci`.

**Every change that ships bumps `version`** in `.claude-plugin/plugin.json` and gets its line in the guide's
changelog ([English](wiki/guide/en/changelog.md), [French](wiki/guide/fr/changelog.md)): `just changelog-check`
checks that the pinned version is above the last released one while the `Unreleased` section is open. The version is
pinned, because each new version installs about 300 MB, so `claude plugin update` says "already at the latest
version" and changes nothing until the string changes, however many commits were pushed.

## Origin and licence

Moonie-Usage started as a plugin of a larger toolbox repository, and lives on its own since version 1.0.0. Licensed
under the GNU Affero General Public License v3.0 only (`AGPL-3.0-only`), see [LICENSE](LICENSE). History: the
[changelog](wiki/guide/en/changelog.md). Guide: [wiki](wiki/index.md).
