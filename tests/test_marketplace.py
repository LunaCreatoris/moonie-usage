"""The repository root is the plugin and its own marketplace, under the names the README installs it with."""

from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
MARKETPLACE = HERE / ".claude-plugin" / "marketplace.json"
MANIFEST = HERE / ".claude-plugin" / "plugin.json"
# The suffixes of the text files the name check reads (justfile, LICENSE and .gitignore have none)
TEXT = {".py", ".md", ".json", ".mjs", ".toml", ".ini", ".txt", ".yml", ""}


def marketplace() -> dict:
    return json.loads(MARKETPLACE.read_text(encoding="utf-8"))


def manifest() -> dict:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def test_the_marketplace_lists_only_this_plugin_from_the_root():
    assert marketplace()["name"] == "moonie-usage"
    assert [(plugin["name"], plugin["source"]) for plugin in marketplace()["plugins"]] == [("moonie-usage", "./")]


def test_the_listed_name_and_description_are_the_manifest_ones():
    listed = marketplace()["plugins"][0]
    assert listed["name"] == manifest()["name"]
    assert listed["description"] == manifest()["description"]


def test_the_readme_installs_it_by_those_names():
    readme = (HERE / "README.md").read_text(encoding="utf-8")
    assert f"claude plugin install moonie-usage@{marketplace()['name']}" in readme
    assert "claude plugin marketplace add " in readme
    assert "--sparse" not in readme


def test_the_readme_states_the_version_rule():
    readme = (HERE / "README.md").read_text(encoding="utf-8")
    assert "bumps `version`" in readme
    # The Agent SDK is gone: nothing large is installed any more.
    assert "300 MB" not in readme and "`just setup`" not in readme
    assert "Nothing else is installed: no Node.js, no npm, no SDK." in readme


def test_no_old_name_is_left():
    # The plugin was renamed: none of its old names may reach a user's settings or commands.
    old = ["usage-plugin", "LUNA_USAGE", "luna-usage", "lunas-toolbox", "Luna's ToolBox"]
    skipped = {".git", "node_modules", "__pycache__", ".worktrees", "decisions"}
    for path in HERE.rglob("*"):
        if path.is_dir() or skipped & set(path.relative_to(HERE).parts) or path.suffix not in TEXT:
            continue
        # The changelog tells users how to move from the old names; CLAUDE.md is the shared rules, copied as they are.
        if path.name in {"test_marketplace.py", "changelog.md", "CLAUDE.md"}:
            continue
        # Finder metadata and share leftovers are not the repository's text.
        if path.name == ".DS_Store" or path.name.startswith(".smbdelete"):
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        found = [name for name in old if name in text]
        assert found == [], f"{path.relative_to(HERE)} still names {found}"
