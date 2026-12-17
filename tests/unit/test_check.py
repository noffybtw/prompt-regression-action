"""`prompt-regression check`: grading, stale recordings, the summary, the comparison, exit codes."""

from __future__ import annotations

import json

import pytest

from prompt_regression.compare import Change, compare, results_to_json
from prompt_regression.engine import CaseResult, Results
from prompt_regression.summary import render
from tests.helpers import run

GOOD_PROMPT = "Triage the message. Answer in JSON.\n"
BAD_PROMPT = "Triage the message and describe it in a sentence.\n"


def record(project, prompt=None):
    if prompt is not None:
        (project / "prompt.md").write_text(prompt, encoding="utf-8")
    code, _, err = run(["record", project, "--provider", "fake"])
    assert code == 0, err


def test_recorded_good_prompt_passes_with_exit_zero(project):
    record(project)
    code, out, err = run(["check", project])
    assert (code, err) == (0, "")
    assert "PASS  double-charge" in out and "2 of 2 cases passed" in out


def test_bad_sample_prompt_drops_answer_in_json_and_is_rerecorded_exit_one(project):
    # the card's bad sample (1): the re-recorded output fails the schema grader
    record(project)
    record(project, BAD_PROMPT)
    code, out, _ = run(["check", project])
    assert code == 1
    assert "FAIL  double-charge: output is not valid JSON" in out
    assert "PASS  thanks" in out  # the content-only case still passes: the table says which broke


def test_bad_sample_prompt_changed_but_not_rerecorded_is_stale_never_a_silent_pass(project):
    # the card's bad sample (2): stale recordings fail with the re-record message
    record(project)
    (project / "prompt.md").write_text(GOOD_PROMPT + "Be brief.\n", encoding="utf-8")
    code, out, err = run(["check", project])
    assert code == 1
    assert (
        "prompt-regression: recordings stale, run "
        "`prompt-regression record <dir> --provider claude-cli` locally" in err
    )
    assert "STALE double-charge" in out and "PASS" not in out and "0 of 2 cases passed" in out
    assert out.splitlines()[-1] == "recordings made by: none"


@pytest.mark.parametrize("what", ["input", "model"])
def test_a_changed_case_input_or_model_is_stale_too(project, what):
    record(project)
    data = json.loads((project / "cases.json").read_text())
    if what == "input":
        data["cases"][0]["input"] += " Please hurry."
    else:
        data["model"] = "another-model"
    (project / "cases.json").write_text(json.dumps(data), encoding="utf-8")
    code, out, err = run(["check", project])
    assert code == 1 and "recordings stale" in err and "STALE" in out


def test_no_recordings_at_all_is_stale_not_pass(project):
    code, _, err = run(["check", project])
    assert code == 1 and "recordings stale" in err


def test_summary_names_the_failing_case_and_the_files_are_written(project, tmp_path):
    record(project, BAD_PROMPT)
    summary, own, results, output = (tmp_path / n for n in ("s.md", "o.md", "r.json", "gh.txt"))
    code, _, _ = run(
        ["check", project, "--summary", summary, "--summary-file", own]
        + ["--write-results", results, "--github-output", output]
    )
    assert code == 1
    text = own.read_text()
    assert "**FAIL** - 1 of 2 cases passed" in text and "Failing: `double-charge`" in text
    assert "Recordings made by: fake" in text
    assert summary.read_text().rstrip("\n") == text.rstrip("\n")
    assert json.loads(results.read_text())["cases"][0] == {
        "id": "double-charge",
        "status": "fail",
        "failures": ["output is not valid JSON"],
    }
    assert output.read_text() == "result=fail\npassed=1\nfailed=1\nstale=0\n"


def test_stale_only_run_reports_result_stale(project, tmp_path):
    output, summary = tmp_path / "gh.txt", tmp_path / "s.md"
    assert run(["check", project, "--github-output", output, "--summary-file", summary])[0] == 1
    assert output.read_text() == "result=stale\npassed=0\nfailed=0\nstale=2\n"
    help_line = "Run `prompt-regression record <dir> --provider claude-cli` locally"
    assert help_line in summary.read_text()


def test_baseline_names_the_regressed_case(project, tmp_path):
    record(project)
    base = tmp_path / "base.json"
    assert run(["check", project, "--write-results", base])[0] == 0
    record(project, BAD_PROMPT)
    code, _, _ = run(["check", project, "--baseline", base, "--summary-file", tmp_path / "s.md"])
    assert code == 1
    assert "| double-charge | regressed | pass | fail |" in (tmp_path / "s.md").read_text()


@pytest.mark.parametrize("content", ["nope", "[]", '{"version": 1, "cases": [{"id": 3}]}'])
def test_unusable_baseline_is_one_error_line_exit_two(project, tmp_path, content):
    record(project)
    (tmp_path / "b.json").write_text(content, encoding="utf-8")
    code, out, err = run(["check", project, "--baseline", tmp_path / "b.json"])
    assert code == 2 and err.count("\n") == 1 and err.startswith("prompt-regression: error:")


def test_compare_lists_regressed_fixed_still_failing_new_and_removed():
    now = Results(
        "m",
        (
            CaseResult("a", "fail"),
            CaseResult("b", "pass"),
            CaseResult("c", "fail"),
            CaseResult("d", "pass"),
            CaseResult("e", "pass"),
        ),
    )
    changes = compare(now, {"a": "pass", "b": "fail", "c": "fail", "e": "pass", "gone": "pass"})
    assert changes == [
        Change("a", "regressed", "pass", "fail"),
        Change("b", "fixed", "fail", "pass"),
        Change("c", "still failing", "fail", "fail"),
        Change("d", "new", "-", "pass"),
        Change("gone", "removed", "pass", "-"),
    ]
    assert json.loads(results_to_json(now))["version"] == 1


def test_summary_cells_cannot_break_the_table_or_inject_markup():
    nasty = CaseResult("x", "fail", ("output has a | pipe\nand <b>tags</b> and `ticks`",))
    text = render(Results("m", (nasty,)))
    row = next(line for line in text.splitlines() if line.startswith("| x "))
    assert row.count("|") == 4 and "<b>" not in row and "`" not in row


def test_unreadable_inputs_are_error_lines_not_tracebacks(project, tmp_path):
    record(project)
    key = next((project / "recordings").iterdir())
    key.write_text("not json", encoding="utf-8")
    assert "cannot be read" in run(["check", project])[2]
    (project / "prompt.md").write_text("  \n", encoding="utf-8")
    assert "prompt.md is empty" in run(["check", project])[2]
    assert run(["check", tmp_path / "nowhere"])[0] == 2
