"""Hard cap on live calls: a counter file with a line per counted call, locked while counting."""

from __future__ import annotations

import fcntl
import json
from collections.abc import Callable
from pathlib import Path

DEFAULT_CAP = 30


class BudgetExceeded(Exception):
    """The next call would pass the cap; it was not made."""


def spend(path: Path, cap: int, kind: str, case: str, now: Callable[[], str]) -> int:
    """Count one call and return its number (1-based); raise BudgetExceeded when the cap is used up.

    The count and the append happen under one exclusive lock, so two processes cannot both take
    the last slot. Every kind of line counts: call, retry and preflight alike.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+", encoding="utf-8") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            handle.seek(0)
            used = sum(1 for line in handle if line.strip())
            if used >= cap:
                raise BudgetExceeded(f"live-call cap {cap} reached ({used} counted calls)")
            number = used + 1
            handle.seek(0, 2)
            handle.write(json.dumps({"n": number, "kind": kind, "case": case, "ts": now()}) + "\n")
            handle.flush()
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)
    return number


def used(path: Path) -> int:
    if not path.is_file():
        return 0
    return sum(1 for line in path.read_text(encoding="utf-8").splitlines() if line.strip())
