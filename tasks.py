"""The plugin's tasks: install the test tools, test, lint, check the changelog and validate it.

Needs nothing outside this folder.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def setup_test() -> int:
    return subprocess.call([sys.executable, "-m", "pip", "install", "-r", "requirements.txt"], cwd=HERE)


def test(extra: list[str]) -> int:
    return subprocess.call([sys.executable, "-m", "pytest", str(HERE / "tests"), *extra], cwd=HERE)


def lint() -> int:
    ruff = [sys.executable, "-m", "ruff"]
    return subprocess.call([*ruff, "check", "."], cwd=HERE) or subprocess.call(
        [*ruff, "format", "--check", "."], cwd=HERE
    )


# Set by the hosted CI, which installs the pinned CLI: there a missing `claude` fails the gate instead of skipping.
VALIDATE_REQUIRED = "MOONIE_USAGE_VALIDATE_REQUIRED"


def validate() -> int:
    claude = shutil.which("claude")
    if claude is None:
        if os.environ.get(VALIDATE_REQUIRED) == "1":
            print(f"validate: failed, `claude` is not on the PATH and {VALIDATE_REQUIRED} is 1", file=sys.stderr)
            return 1
        print("validate: skipped, `claude` is not on the PATH")
        return 0
    # The repository root is both the plugin and its marketplace: one run checks the two manifests.
    return subprocess.call([claude, "plugin", "validate", str(HERE)])


def changelog_check() -> int:
    return subprocess.call([sys.executable, str(HERE / "changelog_check.py")], cwd=HERE)


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    task = argv[:1]
    if task == ["setup-test"]:
        return setup_test()
    if task == ["lint"]:
        return lint()
    if task == ["validate"]:
        return validate()
    if task == ["changelog-check"]:
        return changelog_check()
    if task == ["test"]:
        return test(argv[2:] if argv[1:2] == ["--"] else argv[1:])
    if task == ["ci"]:
        return test([]) or lint() or changelog_check() or validate()
    print(
        "usage: tasks.py test [-- pytest arguments] | setup-test | lint | changelog-check | validate | ci",
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    sys.exit(main())
