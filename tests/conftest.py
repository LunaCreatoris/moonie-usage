"""Shared fixtures: an isolated environment, and a fixed time the tests are set in."""

from __future__ import annotations

from datetime import datetime

import pytest

NOW = datetime(2030, 1, 15, 14, 0).timestamp()


@pytest.fixture
def env(tmp_path) -> dict[str, str]:
    return {"CLAUDE_CONFIG_DIR": str(tmp_path / "config"), "MOONIE_USAGE_STATE_DIR": str(tmp_path / "state")}
