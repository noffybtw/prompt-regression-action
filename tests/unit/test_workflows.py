"""The action and the workflows, read as text: loosened permissions or an unpinned action fail."""

from __future__ import annotations

import re

import pytest

from tests.helpers import ROOT

WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.yml"))
PIN = re.compile(r"uses: actions/[a-z-]+@[0-9a-f]{40} # v[\d.]+$", re.M)


def test_there_are_two_workflows_and_the_action():
    assert [p.name for p in WORKFLOWS] == ["ci.yml", "self-test.yml"]
    assert (ROOT / "action.yml").is_file()


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_workflows_are_read_only_without_secrets_and_with_pinned_actions(path):
    text = path.read_text()
    assert re.search(r"^permissions:\n  contents: read$", text, re.M)
    assert "secrets." not in text and "pull_request_target" not in text and "write" not in text
    assert re.search(r"^on:\n  push: \{ branches: \[main\] \}\n  pull_request:", text, re.M)
    lines = re.findall(r"^\s*(?:- )?uses: .*$", text, re.M)
    assert lines and all(line.strip().endswith("uses: ./") or PIN.search(line) for line in lines)


def test_self_test_runs_the_action_twice_and_asserts_the_red_run_names_the_case():
    text = (ROOT / ".github" / "workflows" / "self-test.yml").read_text()
    assert text.count("uses: ./") == 2
    assert "path: examples/bad-prompt" in text and "continue-on-error: true" in text
    assert "steps.bad.outcome" in text and "double-charge" in text
    assert "steps.good.outcome" in text
    # the composite outputs are read too: the README outputs table is what the self-test checks
    assert "BAD_RESULT: ${{ steps.bad.outputs.result }}" in text
    assert "GOOD_RESULT: ${{ steps.good.outputs.result }}" in text
    assert 'test "$BAD_RESULT" = fail' in text and 'test "$GOOD_RESULT" = pass' in text


def test_action_is_composite_takes_inputs_only_through_env_and_has_no_setup_step():
    text = (ROOT / "action.yml").read_text()
    assert "using: composite" in text and "setup-python" not in text and "node" not in text
    for line in text.splitlines():
        if "${{ inputs." in line:
            assert re.match(r"\s+PR_[A-Z_]+: \$\{\{ inputs\.[a-z-]+ \}\}$", line), line
    assert "args=(check " in text and "python3 -B -m prompt_regression" in text
    assert "github.action_path" in text


def section(text: str, name: str) -> list[str]:
    block = re.search(rf"^{name}:\n((?:  .*\n|\n)+)", text, re.M).group(1)
    return re.findall(r"^  ([a-z-]+):$", block, re.M)


def test_readme_documents_every_input_and_output_of_the_action():
    action = (ROOT / "action.yml").read_text()
    readme = (ROOT / "README.md").read_text()
    names = section(action, "inputs") + section(action, "outputs")
    assert "path" in names and "results-file" in names and len(names) == 13
    for name in names:
        assert f"`{name}`" in readme, name


def test_live_md_gives_every_live_command_the_cap_and_the_counter_file():
    text = (ROOT / "docs" / "LIVE.md").read_text()
    live = [line for line in text.splitlines() if "--provider claude-cli" in line]
    assert len(live) == 3
    assert all("--budget 30" in line or "$C" in line for line in live)
    assert 'C="--calls $L/calls.jsonl --budget 30' in text and "thirty counted calls" in text
