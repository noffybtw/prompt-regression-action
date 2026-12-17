"""The job summary: one Markdown table, failing cases named, the way to re-record when stale."""

from __future__ import annotations

from .compare import Change
from .engine import FAIL, PASS, STALE, Results

STALE_HELP = (
    "Recordings are stale: the prompt, the model or a case input changed since the outputs were "
    "recorded. Run `prompt-regression record <dir> --provider claude-cli` locally and commit "
    "the new recordings."
)
SHOWN = 90


def cell(text: str, limit: int = SHOWN) -> str:
    """Text made safe for one Markdown table cell: no pipes, tags, backticks or line breaks."""
    flat = " ".join(text.split())
    if len(flat) > limit:
        flat = flat[: limit - 3] + "..."
    for bad, good in (("|", "/"), ("<", "("), (">", ")"), ("`", "'"), ("\\", "/")):
        flat = flat.replace(bad, good)
    return flat


def render(results: Results, changes: list[Change] | None = None, title: str = "") -> str:
    passed = len(results.by_status(PASS))
    total = len(results.cases)
    lines = [f"## Prompt regression{': ' + cell(title) if title else ''}", ""]
    verdict = "PASS" if results.ok else "FAIL"
    lines.append(
        f"**{verdict}** - {passed} of {total} cases passed (model `{cell(results.model)}`)"
    )
    lines.append("")
    failed = results.by_status(FAIL)
    stale = results.by_status(STALE)
    if failed:
        lines.append("Failing: " + ", ".join(f"`{cell(c.id)}`" for c in failed))
    if stale:
        lines.append("Stale: " + ", ".join(f"`{cell(c.id)}`" for c in stale))
        lines += ["", STALE_HELP]
    if results.providers:
        lines += ["", "Recordings made by: " + ", ".join(results.providers)]
    lines += ["", "| Case | Result | Detail |", "|---|---|---|"]
    for c in results.cases:
        detail = "; ".join(c.failures) if c.status != PASS else ""
        lines.append(f"| {cell(c.id)} | {c.status} | {cell(detail)} |")
    if changes is not None:
        lines += ["", "### Compared with the base branch", ""]
        if not changes:
            lines.append("No case changed status.")
        else:
            lines += ["| Case | Change | Before | Now |", "|---|---|---|---|"]
            lines += [f"| {cell(c.id)} | {c.kind} | {c.before} | {c.after} |" for c in changes]
    return "\n".join(lines) + "\n"
