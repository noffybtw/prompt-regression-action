from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.helpers import CASES


@pytest.fixture
def project(tmp_path) -> Path:
    """A folder with a prompt and the two-case suite above; no recordings yet."""
    (tmp_path / "prompt.md").write_text("Triage the message. Answer in JSON.\n", encoding="utf-8")
    (tmp_path / "cases.json").write_text(json.dumps(CASES), encoding="utf-8")
    return tmp_path
