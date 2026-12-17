"""Run a suite against recordings: look up each case by key, grade the recorded output."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .cases import Suite
from .graders import grade
from .recordings import load_recording, recording_key

PASS, FAIL, STALE = "pass", "fail", "stale"


@dataclass(frozen=True)
class CaseResult:
    id: str
    status: str
    failures: tuple[str, ...] = ()
    key: str = ""
    provider: str = ""


@dataclass(frozen=True)
class Results:
    model: str
    cases: tuple[CaseResult, ...] = field(default_factory=tuple)

    def by_status(self, status: str) -> list[CaseResult]:
        return [c for c in self.cases if c.status == status]

    @property
    def ok(self) -> bool:
        return all(c.status == PASS for c in self.cases)

    @property
    def providers(self) -> list[str]:
        return sorted({c.provider for c in self.cases if c.provider})


def evaluate(suite: Suite, prompt: str, recordings: Path) -> Results:
    out: list[CaseResult] = []
    for case in suite.cases:
        key = recording_key(suite.model, prompt, case.input)
        rec = load_recording(recordings, key)
        if rec is None:
            out.append(CaseResult(case.id, STALE, ("no recording for this prompt and input",), key))
            continue
        failures = grade(rec["output"], case.checks)
        out.append(
            CaseResult(case.id, FAIL if failures else PASS, tuple(failures), key, rec["provider"])
        )
    return Results(suite.model, tuple(out))
