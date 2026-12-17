"""Compare this run with the results file of the base branch (written by --write-results)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from .engine import PASS, CaseResult, Results

VERSION = 1


class BaselineError(Exception):
    """A baseline file that cannot be used, worded as one line."""


@dataclass(frozen=True)
class Change:
    id: str
    kind: str  # regressed | fixed | still failing | new | removed
    before: str
    after: str


def results_to_json(results: Results) -> str:
    data = {
        "version": VERSION,
        "model": results.model,
        "cases": [
            {"id": c.id, "status": c.status, "failures": list(c.failures)} for c in results.cases
        ],
    }
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def load_baseline(path: Path) -> dict[str, str]:
    """{case id: status} of a results file."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise BaselineError(f"cannot read baseline {path.name}: {type(exc).__name__}") from exc
    except ValueError as exc:
        raise BaselineError(f"baseline {path.name} is not valid JSON") from exc
    if not isinstance(data, dict) or data.get("version") != VERSION:
        raise BaselineError(f"baseline {path.name} is not a results file of version {VERSION}")
    rows = data.get("cases")
    if not isinstance(rows, list):
        raise BaselineError(f"baseline {path.name} has no 'cases' list")
    out: dict[str, str] = {}
    for row in rows:
        if (
            not isinstance(row, dict)
            or not isinstance(row.get("id"), str)
            or row.get("status") not in ("pass", "fail", "stale")
        ):
            raise BaselineError(f"baseline {path.name} has a case without a valid id and status")
        out[row["id"]] = row["status"]
    return out


def compare(current: Results, baseline: dict[str, str]) -> list[Change]:
    """Changes against the baseline; cases with the same status as before are left out."""
    changes: list[Change] = []
    now: dict[str, CaseResult] = {c.id: c for c in current.cases}
    for case in current.cases:
        before = baseline.get(case.id)
        if before is None:
            changes.append(Change(case.id, "new", "-", case.status))
        elif before == PASS and case.status != PASS:
            changes.append(Change(case.id, "regressed", before, case.status))
        elif before != PASS and case.status == PASS:
            changes.append(Change(case.id, "fixed", before, case.status))
        elif before != PASS:
            changes.append(Change(case.id, "still failing", before, case.status))
    for cid, before in baseline.items():
        if cid not in now:
            changes.append(Change(cid, "removed", before, "-"))
    return changes
