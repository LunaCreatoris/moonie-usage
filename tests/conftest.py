"""Shared fixtures: an isolated environment, a fixed time, a fake claude CLI, and /usage streams built by hand."""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime
from pathlib import Path

import pytest

NOW = datetime(2030, 1, 15, 14, 0).timestamp()


@pytest.fixture
def env(tmp_path) -> dict[str, str]:
    return {"CLAUDE_CONFIG_DIR": str(tmp_path / "config"), "MOONIE_USAGE_STATE_DIR": str(tmp_path / "state")}


# ------------------------------------------------------------------ a fake claude CLI

FAKE = """
import json, os, sys, time
from pathlib import Path

here = Path(__file__).resolve().parent
plan = json.loads((here / "plan.json").read_text(encoding="utf-8"))
with (here / "calls.jsonl").open("a", encoding="utf-8") as calls:
    calls.write(json.dumps({"argv": sys.argv[1:], "cwd": os.getcwd()}) + "\\n")
time.sleep(plan["sleep"])
sys.stdout.write(plan["stdout"])
sys.stderr.write(plan["stderr"])
sys.exit(plan["code"])
"""


class FakeClaude:
    """A `claude` executable on a PATH of its own, which prints what a test sets and records how it was called."""

    def __init__(self, folder: Path):
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "fake_claude.py").write_text(FAKE, encoding="utf-8")
        script = folder / "fake_claude.py"
        # The one place that depends on the OS: how a command found on the PATH starts a Python script.
        if os.name == "nt":
            (folder / "claude.cmd").write_text(f'@"{sys.executable}" "{script}" %*\n', encoding="utf-8")
        else:
            launcher = folder / "claude"
            launcher.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{script}" "$@"\n', encoding="utf-8")
            launcher.chmod(0o755)
        self.answer("")

    def answer(self, stdout: str, code: int = 0, stderr: str = "", sleep: float = 0) -> None:
        plan = {"stdout": stdout, "code": code, "stderr": stderr, "sleep": sleep}
        (self.folder / "plan.json").write_text(json.dumps(plan), encoding="utf-8")

    def calls(self) -> list[dict]:
        path = self.folder / "calls.jsonl"
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


@pytest.fixture
def claude(tmp_path, env) -> FakeClaude:
    """A fake claude, alone on the environment's PATH: the real one is never called."""
    fake = FakeClaude(tmp_path / "bin")
    env["PATH"] = str(fake.folder)
    # Windows cannot start Python without it; elsewhere it is absent and nothing is added.
    if "SYSTEMROOT" in os.environ:
        env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
    return fake


# ------------------------------------------------------------------ streams built by hand

RESET_ISO = "2030-01-18T14:00:00+00:00"


def limit(kind, percent, resets_at=RESET_ISO, scope=None, group=None, active=False):
    return {
        "kind": kind,
        "group": group or ("session" if kind == "session" else "weekly"),
        "percent": percent,
        "resets_at": resets_at,
        "scope": scope,
        "severity": "normal",
        "is_active": active,
    }


def model_scope(name):
    return {"model": {"display_name": name}, "surface": None}


def report(limits, extra=None):
    extra = (
        extra
        if extra is not None
        else {
            "is_enabled": False,
            "monthly_limit": None,
            "used_credits": None,
            "utilization": None,
            "currency": None,
        }
    )
    return {"session": {"total_cost_usd": 0}, "rate_limits": {"limits": limits, "extra_usage": extra}}


def stream(usage_report=..., cost=0, is_error=False, assistant=None) -> str:
    """A /usage stream: an init line, an assistant line carrying the report, and a result line."""
    lines = [{"type": "system", "subtype": "init", "model": "test-model"}]
    message = {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": "usage"}]}}
    if assistant is not None:
        message.update(assistant)
    elif usage_report is not ...:
        message["usage_report"] = usage_report
    lines.append(message)
    lines.append({"type": "result", "subtype": "success", "is_error": is_error, "total_cost_usd": cost, "num_turns": 0})
    return "".join(json.dumps(line) + "\n" for line in lines)
