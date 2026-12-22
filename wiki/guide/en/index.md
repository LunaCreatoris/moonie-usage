---
title: Moonie-Usage
description: Moonie-Usage lets Claude Code, and the agents it starts, read your plan's usage without spending a token.
status: Unreleased
order: 50
---

## What Moonie-Usage does {#what-usage-does}

Moonie-Usage is a plugin for Claude Code. It shows how much of your plan you have used: the weekly window, and the
five-hour window when your plan has one, each with its reset time. Claude, and any agent it starts, can read it too,
so a long piece of work can check the usage before it starts something heavy.

- **Reader only**: it has no hooks. It never denies, warns, stops or slows anything down; what to do with the
  reading is up to you, or to the instructions you give Claude.
- **No token spent**: the reading runs Claude Code's own `/usage` command, a local command that makes no model
  request.
- **No credential handled**: it uses the login Claude Code already has, and never reads, copies or stores a password
  or a token.

## Install {#install}

You need Claude Code, Python 3.10 or later, and Node.js with npm.

1. Add the plugin's marketplace, from a clone of its repository (its folder) or from its git URL:
   `claude plugin marketplace add <path-or-git-url>`
2. Install the plugin: `claude plugin install moonie-usage@moonie-usage`

When it caches the plugin, Claude Code installs the Agent SDK the reading needs (about 300 MB for each installed
version). If that fails, the reading says `unknown` and why.

To update: `claude plugin marketplace update moonie-usage`, then `claude plugin update moonie-usage@moonie-usage`.
To turn it off: `claude plugin disable moonie-usage@moonie-usage`.

Using a version before 1.0.0, when the plugin had another name? The
[changelog](changelog.md#unreleased-breaking) says how to move to this one.

## Reading the usage {#reading}

Type `/moonie-usage:usage`, or ask Claude to read the usage. The view shows:

- the name of your plan, such as `Claude Ultra`;
- a progress bar and the reset time for the week;
- the same for the five-hour window, when your plan has one.

A bar turns yellow at 70% and red at 95%. That is only a colour: nothing is blocked.

- A reading younger than a minute is reused, so several agents asking in a row only read once. An older one is
  renewed first, which can take up to a minute.
- When a renewal fails, the view gives the last good reading, with its age and the reason. With none, it says
  `unknown` and why.
- With a Python older than 3.10, the view says `unknown` with that reason rather than failing.

### Language {#language}

`/moonie-usage:config --lang=fr` shows the view in French. Any of the 24 languages offered works, by its locale
(such as `zh_TW`) or its short name (such as `fr`). `/moonie-usage:config` alone shows the current choice.

## Settings {#settings}

Environment variables, for instance in the `env` block of your Claude Code settings:

| Variable | Default | Meaning |
|---|---|---|
| `MOONIE_USAGE_CACHE` | `60` | seconds a reading is reused before it is renewed |
| `MOONIE_USAGE_STATE_DIR` | the platform's user cache folder, then `moonie-usage` | where the plugin keeps its reading and options, in one subfolder per Claude Code configuration folder |
| `MOONIE_USAGE_FILE` | `usage.json` in the state folder | the cached reading |

## Personal use only {#personal-use}

The Claude Agent SDK documentation says that, unless previously approved, Anthropic does not allow third-party
developers to offer claude.ai login or rate limits for their products. Moonie-Usage reads your own usage, for
yourself: do not offer it to others as a product feature.

## Good to know {#good-to-know}

- Each new version installs about 300 MB, so the plugin's version is pinned: `claude plugin update` only brings a
  new version once its number changes.
- What changed in each version, and what to do when you update: [Changelog](changelog.md).
