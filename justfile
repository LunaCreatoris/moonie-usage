# Moonie-Usage: a Claude Code plugin that lets Claude and its agents read the plan's usage.
#
# Recipes only call Python scripts of this repository, through recipe_shell.py (so the folder needs nothing outside
# it): arguments reach the scripts intact on every OS.

set positional-arguments
set windows-shell := ["py", "-3.13", "recipe_shell.py"]
set shell := ["python3", "recipe_shell.py"]

# List every recipe
default:
    @just --list --unsorted

# The plan's usage; a reading older than MOONIE_USAGE_CACHE seconds is renewed first by running claude -p /usage
status:
    @status.py

# Install the Python packages the tests and the lint need (pinned pytest and ruff) with pip, into the Python that runs the recipe
setup-test:
    @tasks.py setup-test

# Run the tests (pytest; a fake claude stands in for the CLI, the real one is never called)
test *ARGS:
    @tasks.py test

# Lint the Python (pinned ruff: rules, then format)
lint:
    @tasks.py lint

# Check the version history of the guide (wiki/guide/<language>/changelog.md) against the git tags
changelog-check:
    @tasks.py changelog-check

# Check the plugin and its marketplace (both at the root) with `claude plugin validate`; skips with a reason when claude is absent, fails instead when MOONIE_USAGE_VALIDATE_REQUIRED=1
validate:
    @tasks.py validate

# The merge gate: the tests, then lint, then the changelog check, then validate
ci:
    @tasks.py ci
