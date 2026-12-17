from __future__ import annotations

import io
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CAPTURED = Path(__file__).parent / "fixtures" / "captured"
BAD = Path(__file__).parent / "bad_samples"
FIXED_TS = "2026-12-17T00:00:00Z"

SCHEMA = {
    "type": "object",
    "required": ["category"],
    "properties": {"category": {"type": "string", "enum": ["billing"]}},
}
CASES = {
    "model": "test-model",
    "cases": [
        {
            "id": "double-charge",
            "input": "I was charged twice for my order.",
            "checks": [{"json_schema": SCHEMA}, {"max_length": 200}],
        },
        {"id": "thanks", "input": "Thanks, great help!", "checks": [{"contains": "other"}]},
    ],
}


def load_captured(name: str) -> dict:
    return json.loads((CAPTURED / name).read_text(encoding="utf-8"))


def now() -> str:
    return FIXED_TS


def run(argv, runner=None):
    """Run the CLI in-process; returns (exit code, stdout text, stderr text)."""
    from prompt_regression.cli import main

    out, err = io.StringIO(), io.StringIO()
    code = main([str(a) for a in argv], out=out, err=err, now=now, runner=runner)
    return code, out.getvalue(), err.getvalue()
