"""The claude-cli provider and `record` against an injected runner with synthetic envelopes."""

from __future__ import annotations

import json
import re
import shlex
import shutil
import subprocess

import pytest

from prompt_regression.budget import DEFAULT_CAP, used
from prompt_regression.cli import main
from prompt_regression.providers import ProviderDown, ProviderError
from prompt_regression.providers.claude_cli import BASE_ARGS, ClaudeCliProvider, read_envelope
from tests.helpers import BAD, ROOT, load_captured, now, run

SUCCESS = load_captured("claude-cli-success.synthetic.json")
ERROR = load_captured("claude-cli-error.synthetic.json")
RAW_SESSION, RAW_UUID = SUCCESS["session_id"], SUCCESS["uuid"]
RAW_EMAIL = "jane.doe@example.com"


class FakeRunner:
    """Stands in for subprocess.run: replies from a script, records every call."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = []

    def __call__(self, argv, **kwargs):
        self.calls.append((argv, kwargs))
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(reply, Exception):
            raise reply
        return subprocess.CompletedProcess(argv, 0, stdout=reply, stderr="")


def envelope(result="{}", **over):
    return json.dumps({**SUCCESS, "result": result, **over})


def provider(runner, spent, retries=1):
    def spend(kind, case):
        spent.append((kind, case))
        return len(spent)

    return ClaudeCliProvider(
        "test-model", spend, runner=runner, workdir_factory=lambda: ".", retries=retries
    )


def test_argv_has_the_confirmed_flags_and_the_prompt_is_the_system_prompt():
    argv = provider(FakeRunner(), []).argv("SYSTEM TEXT")
    assert argv[0] == "claude" and tuple(argv[1 : 1 + len(BASE_ARGS)]) == BASE_ARGS
    assert argv[-4:] == ["--model", "test-model", "--system-prompt", "SYSTEM TEXT"]
    for flag in ("--tools", "--restricted", "--safe-mode", "--no-session-persistence"):
        assert flag in argv


def test_case_input_goes_on_stdin_and_the_model_is_read_from_model_usage():
    runner, spent = FakeRunner(envelope("answer")), []
    done = provider(runner, spent).complete("P", "case text", "c1")
    assert (done.output, done.model) == ("answer", "claude-sonnet-5-5")
    assert runner.calls[0][1]["input"] == "case text" and runner.calls[0][1]["timeout"] == 180
    assert spent == [("call", "c1")]


def test_an_error_envelope_stops_everything_even_with_subtype_success():
    runner, spent = FakeRunner(json.dumps(ERROR)), []
    with pytest.raises(ProviderDown, match="error envelope"):
        provider(runner, spent).complete("P", "i", "c1")
    assert len(spent) == 1  # no retry


def test_a_timeout_or_unreadable_reply_gets_one_counted_retry_then_gives_up():
    spent = []
    runner = FakeRunner(subprocess.TimeoutExpired("claude", 1), "not json at all")
    with pytest.raises(ProviderError, match="no valid reply"):
        provider(runner, spent).complete("P", "i", "c1")
    assert spent == [("call", "c1"), ("retry", "c1")]
    ok = FakeRunner("truncated {", envelope("second try"))
    assert provider(ok, []).complete("P", "i", "c1").output == "second try"


def test_bad_sample_truncated_envelope_is_never_taken_as_an_answer():
    truncated = (BAD / "claude_cli_truncated.json").read_text()
    with pytest.raises(ProviderError):
        provider(FakeRunner(truncated), []).complete("P", "i", "c1")


def test_a_missing_binary_stops_the_recording_after_its_one_counted_call():
    spent = []
    with pytest.raises(ProviderDown, match="cannot start 'claude'"):
        provider(FakeRunner(FileNotFoundError("claude")), spent).complete("P", "i", "c1")
    assert len(spent) == 1


def record_args(project, tmp_path, budget):
    calls = tmp_path / "out" / "calls.jsonl"
    return [
        "record",
        project,
        "--provider",
        "claude-cli",
        "--calls",
        calls,
        "--budget",
        budget,
    ], calls


def test_record_writes_ts_project_model_and_masked_envelope(project, tmp_path):
    runner = FakeRunner(envelope(f'{{"category": "billing", "note": "{RAW_EMAIL}"}}'))
    argv, calls = record_args(project, tmp_path, 30)
    code, out, err = run(argv, runner=runner)
    assert (code, err) == (0, "") and "2 recorded" in out
    files = sorted((project / "recordings").glob("*.json"))
    rec = json.loads(files[0].read_text())
    assert rec["provider"] == "claude-cli" and rec["ts"] == "2026-12-17T00:00:00Z"
    assert (
        rec["project"] == "prompt-regression-action"
        and rec["reported_model"] == "claude-sonnet-5-5"
    )
    assert rec["envelope"]["session_id"] == "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeee1"
    assert rec["envelope"]["modelUsage"]["claude-sonnet-5-5"]["costUSD"] == 0.0187
    assert used(calls) == 2


def test_raw_ids_and_emails_never_reach_disk(project, tmp_path):
    usage = {
        **SUCCESS["modelUsage"],
        RAW_EMAIL: {"costUSD": 0.0},  # an e-mail as a key, lower and upper case
        RAW_EMAIL.upper(): {"note": RAW_EMAIL.upper()},
    }
    reply = envelope(
        f'{{"summary": "write to {RAW_EMAIL} or {RAW_EMAIL.upper()}"}}',
        modelUsage=usage,
        by_session={RAW_SESSION: [{"uuid": RAW_UUID}]},  # a raw id as a key
    )
    argv, calls = record_args(project, tmp_path, 30)
    assert run(argv, runner=FakeRunner(reply))[0] == 0
    run(["check", project, "--summary-file", tmp_path / "out" / "s.md"])
    texts = [p.read_text() for p in tmp_path.rglob("*") if p.is_file()]
    assert len(texts) >= 5
    for text in texts:
        assert RAW_SESSION not in text and RAW_UUID not in text
        assert RAW_EMAIL not in text.lower()
    assert any("<email>" in t for t in texts)
    stored = json.loads(sorted((project / "recordings").glob("*.json"))[0].read_text())
    assert sorted(stored["envelope"]["modelUsage"]) == ["<email>", "<email>#2", "claude-sonnet-5-5"]


def test_the_cap_stops_the_recording_leaves_the_rest_missing_and_exits_one(project, tmp_path):
    runner = FakeRunner(envelope("{}"))
    argv, calls = record_args(project, tmp_path, 1)
    code, out, err = run(argv, runner=runner)
    assert code == 1 and "live-call cap 1 reached" in err and "1 recorded" in err
    assert used(calls) == 1 and len(runner.calls) == 1
    assert len(list((project / "recordings").glob("*.json"))) == 1
    assert run(argv, runner=runner)[0] == 1 and len(runner.calls) == 1  # refused before any start


def providers_on_disk(project):
    return {json.loads(p.read_text())["provider"] for p in (project / "recordings").iterdir()}


def test_a_real_recording_replaces_a_fake_one_but_never_the_other_way(project, tmp_path):
    assert run(["record", project, "--provider", "fake"])[0] == 0
    argv, _ = record_args(project, tmp_path, 30)
    runner = FakeRunner(envelope("{}"))
    assert run(argv, runner=runner)[0] == 0 and len(runner.calls) == 2
    assert providers_on_disk(project) == {"claude-cli"}
    assert run(argv, runner=runner)[0] == 0 and len(runner.calls) == 2  # kept, no new call
    assert "0 recorded, 2 kept" in run(["record", project, "--provider", "fake"])[1]
    code, out, err = run(["record", project, "--provider", "fake", "--force"])
    assert (code, out.splitlines()[-1]) == (0, "0 recorded, 2 kept as they were")
    assert providers_on_disk(project) == {"claude-cli"} and err.count("\n") == 2
    assert err.count("never replaces a recording made by 'claude-cli'") == 2
    assert run([*argv, "--force"], runner=runner)[0] == 0 and len(runner.calls) == 4  # real may


def test_record_names_its_provider_there_is_no_default(project):
    code, out, err = run(["record", project])
    assert (code, out) == (2, "") and err.count("\n") == 1
    assert "--provider claude-cli" in err and "--provider fake" in err
    assert not (project / "recordings").exists()


@pytest.mark.parametrize("budget", ["0", str(DEFAULT_CAP + 1), "300"])
@pytest.mark.parametrize("command", ["record", "preflight"])
def test_a_budget_outside_one_to_the_cap_is_refused_before_any_call(
    project, tmp_path, command, budget
):
    runner = FakeRunner(envelope("{}"))
    target = [project] if command == "record" else []
    argv = [command, *target, "--provider", "claude-cli", "--calls", tmp_path / "c.jsonl"]
    code, out, err = run([*argv, "--budget", budget], runner=runner)
    assert (code, out, len(runner.calls)) == (2, "", 0) and err.count("\n") == 1
    assert ("at least 1" if budget == "0" else f"above the hard cap of {DEFAULT_CAP}") in err


@pytest.mark.parametrize("command", ["record", "preflight"])
def test_claude_cli_needs_an_explicit_counter_file(project, tmp_path, monkeypatch, command):
    monkeypatch.chdir(tmp_path)
    runner = FakeRunner(envelope("{}"))
    target = [project] if command == "record" else []
    code, out, err = run([command, *target, "--provider", "claude-cli"], runner=runner)
    assert (code, out, len(runner.calls)) == (2, "", 0) and err.count("\n") == 1
    assert "needs --calls FILE" in err and not list(tmp_path.rglob("*.jsonl"))


def test_the_check_names_every_provider_that_made_a_recording(project, tmp_path):
    assert run(["record", project, "--provider", "fake"])[0] == 0
    argv, _ = record_args(project, tmp_path, 30)
    assert run([*argv, "--only", "thanks"], runner=FakeRunner(envelope("other")))[0] == 0
    out = run(["check", project])[1]
    assert out.splitlines()[-1] == "recordings made by: claude-cli, fake"


def test_reported_model_prefers_the_requested_one_then_the_only_one_then_all_sorted():
    def model_of(usage, requested="claude-sonnet-5-5"):
        return read_envelope(envelope("x", modelUsage=usage), requested)[0].model

    helper = {"claude-helper": {}, "claude-sonnet-5-5": {}}
    assert model_of(helper) == "claude-sonnet-5-5"  # the requested key, not the first one
    assert model_of({"claude-other": {}}) == "claude-other"
    assert model_of({"z-model": {}, "a-model": {}}) == ["a-model", "z-model"]
    assert model_of({}) == "claude-sonnet-5-5"


def test_preflight_is_one_counted_call_and_fails_on_an_error_envelope(tmp_path):
    calls = tmp_path / "calls.jsonl"
    argv = ["preflight", "--provider", "claude-cli", "--calls", calls, "--budget", "30"]
    ok = FakeRunner(envelope("pong"))
    code, out, _ = run(argv, runner=ok)
    assert code == 0 and "preflight ok: model claude-sonnet-5-5, 1 counted call(s)" in out
    bad = FakeRunner(json.dumps(ERROR))
    code, _, err = run(argv, runner=bad)
    assert code == 1 and "preflight failed" in err and used(calls) == 2


def test_preflight_never_retries_an_unreadable_reply(tmp_path):
    calls = tmp_path / "calls.jsonl"
    runner = FakeRunner("not json at all", envelope("pong"))
    code, _, err = run(["preflight", "--provider", "claude-cli", "--calls", calls], runner=runner)
    assert code == 1 and "preflight failed: no valid reply" in err
    assert len(runner.calls) == 1 and used(calls) == 1


def test_preflight_is_counted_as_kind_preflight_and_the_cap_covers_it(project, tmp_path):
    cases = [
        {"id": f"c{i}", "input": f"message {i}", "checks": [{"contains": "x"}]}
        for i in range(DEFAULT_CAP)
    ]
    (project / "cases.json").write_text(json.dumps({"model": "m", "cases": cases}), "utf-8")
    calls, runner = tmp_path / "calls.jsonl", FakeRunner(envelope("pong"))
    assert run(["preflight", "--provider", "claude-cli", "--calls", calls], runner=runner)[0] == 0
    argv = ["record", project, "--provider", "claude-cli", "--calls", calls]
    code, _, err = run(argv, runner=runner)
    assert code == 1 and f"live-call cap {DEFAULT_CAP} reached" in err
    assert len(runner.calls) == DEFAULT_CAP == used(calls)
    kinds = [json.loads(line)["kind"] for line in calls.read_text().splitlines()]
    assert kinds == ["preflight"] + ["call"] * (DEFAULT_CAP - 1)


def live_md_commands():
    """The prompt-regression lines of docs/LIVE.md with $L and $C expanded, as argv lists."""
    text = (ROOT / "docs" / "LIVE.md").read_text()
    block = re.search(r"```bash\n(.*?)```", text, re.S).group(1)
    names = dict(re.findall(r'^([A-Z])="?([^"\n]*)"?$', block, re.M))
    lines = [ln for ln in block.splitlines() if ln.startswith("prompt-regression ")]

    def expand(line: str) -> str:
        for _ in range(2):  # $C holds $L
            line = re.sub(r"\$([A-Z])\b", lambda m: names[m.group(1)], line)
        return line

    return [shlex.split(expand(ln))[1:] for ln in lines]


def test_the_live_md_commands_run_as_written_within_the_cap(tmp_path, monkeypatch):
    # without the committed live recordings, as before the run (a real recording is never redone)
    ignore = shutil.ignore_patterns("recordings")
    shutil.copytree(ROOT / "examples", tmp_path / "examples", ignore=ignore)
    monkeypatch.chdir(tmp_path)
    runner = FakeRunner(envelope('{"category": "billing", "urgency": "high", "summary": "s"}'))
    commands = live_md_commands()
    assert [c[0] for c in commands] == ["preflight", "record", "check", "record", "check"]
    for argv in commands:
        code, _, err = run(argv, runner=runner)
        assert code in ((0,) if argv[0] != "check" else (0, 1)), (argv, err)
    assert len(runner.calls) == used(tmp_path / "results" / "live" / "calls.jsonl") == 21
    assert providers_on_disk(tmp_path / "examples") == {"claude-cli"}


def test_the_fake_provider_needs_no_counter_file_and_no_runner(project, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert main(["record", str(project), "--provider", "fake"], now=now) == 0
    assert not (tmp_path / "results").exists()
