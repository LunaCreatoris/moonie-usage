"""The plugin's tasks: install what it needs, test, lint, check the changelog and validate it.

Needs nothing outside this folder.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def setup() -> int:
    npm = shutil.which("npm")
    if npm is None:
        print("setup: `npm` is not on the PATH: install Node.js first", file=sys.stderr)
        return 1
    return subprocess.call([npm, "ci", "--ignore-scripts", "--no-audit", "--no-fund"], cwd=HERE)


def setup_test() -> int:
    return subprocess.call([sys.executable, "-m", "pip", "install", "-r", "requirements.txt"], cwd=HERE)


def test(extra: list[str]) -> int:
    code = subprocess.call([sys.executable, "-m", "pytest", str(HERE / "tests"), *extra], cwd=HERE)
    node = shutil.which("node")
    if node is None:
        print("test: `node` is not on the PATH, the Node tests cannot run", file=sys.stderr)
        return code or 1
    return code or subprocess.call([node, "--test", *map(str, sorted((HERE / "tests").glob("*.test.mjs")))], cwd=HERE)


def lint() -> int:
    ruff = [sys.executable, "-m", "ruff"]
    return subprocess.call([*ruff, "check", "."], cwd=HERE) or subprocess.call(
        [*ruff, "format", "--check", "."], cwd=HERE
    )


def validate() -> int:
    claude = shutil.which("claude")
    if claude is None:
        print("validate: skipped, `claude` is not on the PATH")
        return 0
    # The repository root is both the plugin and its marketplace: one run checks the two manifests.
    return subprocess.call([claude, "plugin", "validate", str(HERE)])


def changelog_check() -> int:
    return subprocess.call([sys.executable, str(HERE / "changelog_check.py")], cwd=HERE)


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    task = argv[:1]
    if task == ["setup"]:
        return setup()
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
        "usage: tasks.py setup | test [-- pytest arguments] | setup-test | lint | changelog-check | validate | ci",
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    sys.exit(main())
