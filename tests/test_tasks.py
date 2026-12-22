"""The plugin's own tasks."""

from __future__ import annotations

import json

import tasks


def test_an_unknown_task_prints_its_usage(capsys):
    assert tasks.main(["nope"]) == 2
    assert "setup | test" in capsys.readouterr().err


def test_setup_without_npm_says_what_to_install(monkeypatch, capsys):
    monkeypatch.setattr(tasks.shutil, "which", lambda name: None)
    assert tasks.setup() == 1
    assert "install Node.js" in capsys.readouterr().err


def test_setup_installs_the_sdk_at_the_plugin_root_as_claude_code_does(monkeypatch):
    calls = []

    def fake_call(command, cwd):
        calls.append((command, cwd))
        return 0

    monkeypatch.setattr(tasks.shutil, "which", lambda name: "npm")
    monkeypatch.setattr(tasks.subprocess, "call", fake_call)
    assert tasks.main(["setup"]) == 0
    assert calls == [(["npm", "ci", "--ignore-scripts", "--no-audit", "--no-fund"], tasks.HERE)]


def test_setup_test_installs_the_pinned_requirements(monkeypatch):
    calls = []

    def fake_call(command, cwd):
        calls.append((command, cwd))
        return 7

    monkeypatch.setattr(tasks.subprocess, "call", fake_call)
    assert tasks.main(["setup-test"]) == 7
    assert calls == [([tasks.sys.executable, "-m", "pip", "install", "-r", "requirements.txt"], tasks.HERE)]


def test_validate_skips_with_a_reason_when_claude_is_absent(monkeypatch, capsys):
    monkeypatch.setattr(tasks.shutil, "which", lambda name: None)
    assert tasks.validate() == 0
    assert "skipped" in capsys.readouterr().out


def test_validate_checks_the_root_once_for_the_plugin_and_its_marketplace(monkeypatch, tmp_path):
    calls = []

    def fake_call(command):
        calls.append(command)
        return 0

    monkeypatch.setattr(tasks, "HERE", tmp_path)
    monkeypatch.setattr(tasks.shutil, "which", lambda name: "claude")
    monkeypatch.setattr(tasks.subprocess, "call", fake_call)
    assert tasks.validate() == 0
    assert calls == [["claude", "plugin", "validate", str(tmp_path)]]


def test_changelog_check_runs_the_checker_with_this_python(monkeypatch):
    calls = []

    def fake_call(command, cwd):
        calls.append((command, cwd))
        return 5

    monkeypatch.setattr(tasks.subprocess, "call", fake_call)
    assert tasks.main(["changelog-check"]) == 5
    assert calls == [([tasks.sys.executable, str(tasks.HERE / "changelog_check.py")], tasks.HERE)]


def test_validate_reports_the_first_failure(monkeypatch, tmp_path):
    plugin = tmp_path / "moonie-usage"
    plugin.mkdir()
    monkeypatch.setattr(tasks, "HERE", plugin)
    monkeypatch.setattr(tasks.shutil, "which", lambda name: "claude")
    monkeypatch.setattr(tasks.subprocess, "call", lambda command: 3)
    assert tasks.validate() == 3


def test_ci_runs_the_tests_lint_changelog_then_validate_and_stops_at_a_red_step(monkeypatch):
    order = []

    def step(name, code=0):
        return lambda *args: order.append(name) or code

    monkeypatch.setattr(tasks, "test", step("test", 1))
    monkeypatch.setattr(tasks, "lint", step("lint"))
    monkeypatch.setattr(tasks, "changelog_check", step("changelog-check"))
    monkeypatch.setattr(tasks, "validate", step("validate"))
    assert tasks.main(["ci"]) == 1
    assert order == ["test"]
    order.clear()
    monkeypatch.setattr(tasks, "test", step("test"))
    monkeypatch.setattr(tasks, "lint", step("lint", 4))
    assert tasks.main(["ci"]) == 4
    assert order == ["test", "lint"]
    order.clear()
    monkeypatch.setattr(tasks, "lint", step("lint"))
    monkeypatch.setattr(tasks, "changelog_check", step("changelog-check", 6))
    assert tasks.main(["ci"]) == 6
    assert order == ["test", "lint", "changelog-check"]
    order.clear()
    monkeypatch.setattr(tasks, "changelog_check", step("changelog-check"))
    assert tasks.main(["ci"]) == 0
    assert order == ["test", "lint", "changelog-check", "validate"]


def test_lint_checks_then_checks_the_format_with_the_pinned_ruff(monkeypatch):
    calls = []

    def fake_call(command, cwd):
        calls.append((command, cwd))
        return 0

    monkeypatch.setattr(tasks.subprocess, "call", fake_call)
    assert tasks.main(["lint"]) == 0
    ruff = [tasks.sys.executable, "-m", "ruff"]
    assert calls == [([*ruff, "check", "."], tasks.HERE), ([*ruff, "format", "--check", "."], tasks.HERE)]


def test_lint_stops_at_the_first_red_step(monkeypatch):
    calls = []
    monkeypatch.setattr(tasks.subprocess, "call", lambda command, cwd: calls.append(command) or 3)
    assert tasks.lint() == 3
    assert len(calls) == 1


def test_ruff_is_pinned_and_lint_is_a_recipe():
    requirements = (tasks.HERE / "requirements.txt").read_text(encoding="utf-8")
    assert "ruff==0.16.10" in requirements.splitlines()
    justfile = (tasks.HERE / "justfile").read_text(encoding="utf-8")
    assert "lint:\n    @tasks.py lint\n" in justfile
    assert "changelog-check:\n    @tasks.py changelog-check\n" in justfile


def test_every_python_file_of_the_plugin_is_linted():
    config = (tasks.HERE / "ruff.toml").read_text(encoding="utf-8")
    assert 'extend-exclude = ["node_modules", ".worktrees"]' in config


def test_test_passes_extra_arguments_after_a_double_dash(monkeypatch):
    seen = []
    monkeypatch.setattr(tasks, "test", lambda extra: seen.append(extra) or 0)
    assert tasks.main(["test", "--", "-k", "x"]) == 0
    assert tasks.main(["test", "-q"]) == 0
    assert seen == [["-k", "x"], ["-q"]]


def test_the_sdk_manifest_at_the_plugin_root_pins_the_sdk_exactly():
    version = json.loads((tasks.HERE / "package.json").read_text(encoding="utf-8"))["dependencies"][
        "@anthropic-ai/claude-agent-sdk"
    ]
    assert version[0].isdigit(), "the SDK must be pinned to an exact version"
    lock = json.loads((tasks.HERE / "package-lock.json").read_text(encoding="utf-8"))
    assert lock["lockfileVersion"] in (2, 3), "Claude Code only installs from lockfile versions 2 and 3"
