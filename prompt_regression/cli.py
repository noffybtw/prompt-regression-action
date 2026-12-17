"""Command line: check | record | preflight. Exit 0 ok, 1 failed / stale / stopped, 2 bad input."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, TextIO

from . import __version__
from .budget import DEFAULT_CAP, BudgetExceeded, spend, used
from .cases import CaseError, load_suite
from .compare import BaselineError, compare, load_baseline, results_to_json
from .engine import FAIL, PASS, STALE, evaluate
from .graders import GRADERS
from .providers import ProviderDown, ProviderError
from .providers.claude_cli import (
    PREFLIGHT_INPUT,
    PREFLIGHT_SYSTEM,
    ClaudeCliProvider,
)
from .providers.fake import FakeProvider
from .recordings import (
    PROJECT,
    RecordingError,
    load_recording,
    normalise_prompt,
    recording_key,
    write_recording,
)
from .summary import render

PROG = "prompt-regression"
STALE_LINE = (
    "recordings stale, run `prompt-regression record <dir> --provider claude-cli` locally and "
    "commit the new files in the recordings folder"
)


class UsageError(Exception):
    """Bad input of the command, worded as one line."""


def utc_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def read_prompt(path: Path) -> str:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise UsageError(f"cannot read prompt {path.name}: {type(exc).__name__}") from exc
    except UnicodeDecodeError as exc:
        raise UsageError(f"prompt {path.name} is not UTF-8 text") from exc
    if not text.strip():
        raise UsageError(f"prompt {path.name} is empty")
    return text


def paths_of(args: argparse.Namespace) -> tuple[Path, Path, Path]:
    base = Path(args.dir)
    if not base.is_dir():
        raise UsageError(f"{args.dir}: not a directory")
    return (
        Path(args.prompt) if args.prompt else base / "prompt.md",
        Path(args.cases) if args.cases else base / "cases.json",
        Path(args.recordings) if args.recordings else base / "recordings",
    )


def write_github_output(path: str, values: dict[str, str]) -> None:
    with open(path, "a", encoding="utf-8") as handle:
        for name, value in values.items():
            handle.write(f"{name}={value}\n")


def cmd_check(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    prompt_path, cases_path, rec_dir = paths_of(args)
    suite = load_suite(cases_path, set(GRADERS))
    prompt = read_prompt(prompt_path)
    results = evaluate(suite, prompt, rec_dir)
    changes = None
    if args.baseline:
        changes = compare(results, load_baseline(Path(args.baseline)))
    for case in results.cases:
        detail = f": {'; '.join(case.failures)}" if case.status != PASS else ""
        print(f"{case.status.upper():5} {case.id}{detail}", file=out)
    passed = len(results.by_status(PASS))
    failed = len(results.by_status(FAIL))
    stale = len(results.by_status(STALE))
    print(f"{passed} of {len(results.cases)} cases passed", file=out)
    print(f"recordings made by: {', '.join(results.providers) or 'none'}", file=out)
    markdown = render(results, changes, args.title or "")
    for target in args.summary or []:
        with open(target, "a", encoding="utf-8") as handle:
            handle.write(markdown + "\n")
    if args.summary_file:
        Path(args.summary_file).write_text(markdown, encoding="utf-8")
    if args.write_results:
        Path(args.write_results).write_text(results_to_json(results), encoding="utf-8")
    if args.github_output:
        write_github_output(
            args.github_output,
            {
                "result": "pass" if results.ok else ("stale" if stale and not failed else "fail"),
                "passed": str(passed),
                "failed": str(failed),
                "stale": str(stale),
            },
        )
    if stale:
        print(f"{PROG}: {STALE_LINE}", file=err)
    return 0 if results.ok else 1


def need_live_args(args: argparse.Namespace) -> None:
    """record names its provider; claude-cli (and so preflight) needs the counter file."""
    if args.command == "preflight" and args.provider != "claude-cli":
        raise UsageError("preflight needs --provider claude-cli")
    if args.provider is None:
        raise UsageError(
            "record needs --provider claude-cli (real answers) or --provider fake "
            "(an offline stand-in)"
        )
    if args.provider == "claude-cli" and not args.calls:
        raise UsageError("--provider claude-cli needs --calls FILE (the counter of live calls)")


def make_provider(args: argparse.Namespace, model: str, now: Callable[[], str], runner: Any):
    if args.provider == "fake":
        return FakeProvider(model)
    budget_file = Path(args.calls)

    def counted(kind: str, case: str) -> int:
        return spend(budget_file, args.budget, kind, case, now)

    extra = {"runner": runner} if runner is not None else {}
    return ClaudeCliProvider(model, counted, timeout_s=args.timeout, **extra)


def cmd_record(args: argparse.Namespace, out: TextIO, err: TextIO, now, runner) -> int:
    prompt_path, cases_path, rec_dir = paths_of(args)
    suite = load_suite(cases_path, set(GRADERS))
    prompt = read_prompt(prompt_path)
    wanted = set(args.only.split(",")) if args.only else None
    if wanted is not None:
        unknown = sorted(wanted - {c.id for c in suite.cases})
        if unknown:
            raise UsageError(f"--only: unknown case id(s): {', '.join(unknown)}")
    provider = make_provider(args, suite.model, now, runner)
    recorded = skipped = 0
    for case in suite.cases:
        if wanted is not None and case.id not in wanted:
            continue
        key = recording_key(suite.model, prompt, case.input)
        existing = load_recording(rec_dir, key)
        # a recording is kept unless --force, or it is a fake one and a real provider is
        # recording; a fake never replaces a real one, not even with --force
        replace = existing is None or args.force
        if existing is not None and existing["provider"] == "fake" and provider.name != "fake":
            replace = True
        if existing is not None and existing["provider"] != "fake" and provider.name == "fake":
            if args.force:
                print(
                    f"{PROG}: kept {case.id}: the fake provider never replaces a recording "
                    f"made by {existing['provider']!r}",
                    file=err,
                )
            replace = False
        if not replace:
            skipped += 1
            continue
        try:
            done = provider.complete(normalise_prompt(prompt), case.input, case.id)
        except (BudgetExceeded, ProviderDown, ProviderError) as exc:
            print(f"{PROG}: stopped: {exc}; {recorded} recorded, the rest is missing", file=err)
            return 1
        record: dict[str, Any] = {
            "digest": key,
            "case_id": case.id,
            "model": suite.model,
            "reported_model": done.model,
            "provider": provider.name,
            "ts": now(),
            "project": PROJECT,
            "output": done.output,
        }
        if done.envelope is not None:
            record["envelope"] = done.envelope
        write_recording(rec_dir, record)
        recorded += 1
        print(f"recorded {case.id} ({provider.name})", file=out)
    print(f"{recorded} recorded, {skipped} kept as they were", file=out)
    return 0


def cmd_preflight(args: argparse.Namespace, out: TextIO, err: TextIO, now, runner) -> int:
    model = args.model
    provider = make_provider(args, model, now, runner)
    provider.retries = 0  # exactly one counted call
    try:
        done = provider.complete(PREFLIGHT_SYSTEM, PREFLIGHT_INPUT, "preflight", "preflight")
    except (BudgetExceeded, ProviderDown, ProviderError) as exc:
        print(f"{PROG}: preflight failed: {exc}", file=err)
        return 1
    model_text = done.model if isinstance(done.model, str) else ", ".join(done.model)
    print(f"preflight ok: model {model_text}, {used(Path(args.calls))} counted call(s)", file=out)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog=PROG, description=__doc__)
    parser.add_argument("--version", action="version", version=f"{PROG} {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    def common(p: argparse.ArgumentParser) -> None:
        p.add_argument(
            "dir", nargs="?", default=".", help="folder with prompt.md, cases.json, recordings/"
        )
        p.add_argument("--prompt", help="prompt file (default DIR/prompt.md)")
        p.add_argument("--cases", help="case file (default DIR/cases.json)")
        p.add_argument("--recordings", help="recordings folder (default DIR/recordings)")

    check = sub.add_parser(
        "check", help="grade the recorded outputs; fail on a failed or stale case"
    )
    common(check)
    check.add_argument("--baseline", help="results file of the base branch (from --write-results)")
    check.add_argument("--write-results", help="write this run's results (JSON) to a file")
    check.add_argument("--summary", action="append", help="append the Markdown summary to a file")
    check.add_argument("--summary-file", help="write the Markdown summary to a file (overwrite)")
    check.add_argument("--github-output", help="append result/passed/failed/stale to this file")
    check.add_argument("--title", help="heading suffix for the summary")

    def live(p: argparse.ArgumentParser) -> None:
        p.add_argument("--provider", choices=("fake", "claude-cli"), help="no default")
        p.add_argument("--calls", help="counter file of live calls (required for claude-cli)")
        p.add_argument(
            "--budget",
            type=int,
            default=DEFAULT_CAP,
            help=f"cap of counted calls in the --calls file, 1 to {DEFAULT_CAP}",
        )
        p.add_argument("--timeout", type=float, default=180, help="seconds per live call")

    record = sub.add_parser("record", help="record the outputs of a provider for every case")
    common(record)
    live(record)
    record.add_argument("--only", help="comma-separated case ids")
    record.add_argument(
        "--force", action="store_true", help="record again even if already recorded"
    )

    pre = sub.add_parser("preflight", help="one counted live call to see the CLI works")
    live(pre)
    pre.add_argument("--model", default="claude-sonnet-5-5")
    return parser


def main(
    argv: Sequence[str] | None = None,
    out: TextIO | None = None,
    err: TextIO | None = None,
    now: Callable[[], str] = utc_now,
    runner: Any = None,
) -> int:
    out, err = out or sys.stdout, err or sys.stderr
    args = build_parser().parse_args(argv)
    try:
        if getattr(args, "budget", 1) < 1:
            raise UsageError("--budget must be at least 1")
        if getattr(args, "budget", 1) > DEFAULT_CAP:
            raise UsageError(
                f"--budget {args.budget} is above the hard cap of {DEFAULT_CAP} counted calls"
            )
        if args.command == "check":
            return cmd_check(args, out, err)
        need_live_args(args)
        if args.command == "record":
            return cmd_record(args, out, err, now, runner)
        return cmd_preflight(args, out, err, now, runner)
    except (CaseError, RecordingError, BaselineError, UsageError) as exc:
        print(f"{PROG}: error: {exc}", file=err)
        return 2
    except OSError as exc:
        print(f"{PROG}: error: {type(exc).__name__} on {exc.filename or 'a file'}", file=err)
        return 2
