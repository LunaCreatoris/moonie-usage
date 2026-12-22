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
multi-plugin marketplace and restoring `--sparse` in the README and its test.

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
`github` key in its front matter: the repository has no public remote.
