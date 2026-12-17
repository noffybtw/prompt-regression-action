"""The hard cap: counted before the call, locked, no off-by-one."""

from __future__ import annotations

import subprocess
import sys
import textwrap

import pytest

from prompt_regression.budget import BudgetExceeded, spend, used
from tests.helpers import ROOT, now


def test_the_cap_is_exact_call_number_cap_runs_and_the_next_is_refused(tmp_path):
    path = tmp_path / "results" / "calls.jsonl"
    assert [spend(path, 3, "call", f"c{i}", now) for i in range(3)] == [1, 2, 3]
    with pytest.raises(BudgetExceeded, match="cap 3 reached"):
        spend(path, 3, "call", "c3", now)
    assert used(path) == 3 and len(path.read_text().splitlines()) == 3


def test_every_kind_counts_and_each_line_carries_number_kind_case_and_ts(tmp_path):
    path = tmp_path / "calls.jsonl"
    spend(path, 5, "call", "a", now)
    spend(path, 5, "retry", "a", now)
    spend(path, 5, "preflight", "preflight", now)
    lines = path.read_text().splitlines()
    assert '"kind": "retry"' in lines[1] and '"n": 3' in lines[2] and '"ts": "2026' in lines[0]
    assert used(path) == 3 and used(tmp_path / "none.jsonl") == 0


def test_two_processes_cannot_both_take_the_last_slot(tmp_path):
    path, go = tmp_path / "calls.jsonl", tmp_path / "go"
    script = textwrap.dedent(
        """
        import sys
        from pathlib import Path
        from prompt_regression.budget import BudgetExceeded, spend
        path, go = Path(sys.argv[1]), Path(sys.argv[2])
        while not go.exists():  # all processes start counting at the same moment
            pass
        for _ in range(60):
            try:
                spend(path, 100, "call", "x", lambda: "t")
            except BudgetExceeded:
                pass
        """
    )
    procs = [
        subprocess.Popen([sys.executable, "-c", script, str(path), str(go)], cwd=ROOT)
        for _ in range(8)
    ]
    go.write_text("go")
    assert [p.wait(timeout=120) for p in procs] == [0] * 8
    numbers = sorted(int(line.split(",")[0][6:]) for line in path.read_text().splitlines())
    assert used(path) == 100 and numbers == list(range(1, 101))
