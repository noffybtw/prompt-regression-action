"""The committed example: both folders, the fake recordings, determinism, pinned raw outputs."""

from __future__ import annotations

import html
import json
import os
import re
import subprocess
import sys

import pytest

from tests.helpers import ROOT, run

EXAMPLES = ROOT / "examples"
BAD = EXAMPLES / "bad-prompt"


def test_examples_pass_every_case_with_exit_zero():
    code, out, err = run(["check", EXAMPLES])
    assert (code, err) == (0, "") and "10 of 10 cases passed" in out
    assert out.splitlines()[-1] == "recordings made by: fake"


def test_bad_prompt_example_fails_naming_the_case_and_the_grader():
    code, out, _ = run(["check", BAD])
    assert code == 1
    assert "FAIL  double-charge: output is not valid JSON" in out
    assert "2 of 10 cases passed" in out and "recordings made by: fake" in out


def test_the_bad_prompt_differs_from_the_good_one_only_by_the_json_instruction():
    assert "answer in JSON" in (EXAMPLES / "prompt.md").read_text()
    assert "json" not in (BAD / "prompt.md").read_text().lower()
    assert (EXAMPLES / "cases.json").read_bytes() == (BAD / "cases.json").read_bytes()


def without_ts(path):
    data = json.loads(path.read_text())
    data.pop("ts")
    return data


@pytest.mark.parametrize("folder", [EXAMPLES, BAD])
def test_committed_fake_recordings_are_what_the_fake_provider_writes_now(folder, tmp_path):
    for name in ("prompt.md", "cases.json"):
        (tmp_path / name).write_bytes((folder / name).read_bytes())
    assert run(["record", tmp_path, "--provider", "fake"])[0] == 0
    fresh = sorted((tmp_path / "recordings").iterdir())
    committed = sorted((folder / "recordings").iterdir())
    assert [p.name for p in fresh] == [p.name for p in committed] and len(fresh) == 10
    assert [without_ts(p) for p in fresh] == [without_ts(p) for p in committed]
    assert {json.loads(p.read_text())["provider"] for p in committed} == {"fake"}


def test_output_is_the_same_in_separate_interpreters_with_different_hash_seeds(tmp_path):
    seen = set()
    for seed in ("1", "2", "3"):
        env = {**os.environ, "PYTHONHASHSEED": seed, "PYTHONPATH": str(ROOT)}
        work = tmp_path / seed
        work.mkdir()
        for name in ("prompt.md", "cases.json"):
            (work / name).write_bytes((EXAMPLES / name).read_bytes())
        cmd = [sys.executable, "-m", "prompt_regression"]
        subprocess.run(
            [*cmd, "record", str(work), "--provider", "fake"],
            env=env,
            check=True,
            capture_output=True,
        )
        text = subprocess.run(
            [*cmd, "check", str(work)], env=env, check=True, capture_output=True, text=True
        ).stdout
        seen.add(
            (
                text,
                tuple(json.dumps(without_ts(p)) for p in sorted((work / "recordings").iterdir())),
            )
        )
    assert len(seen) == 1


def raw_output(argv) -> str:
    """The text a raw results file holds: the check output, then the exit code line."""
    code, out, err = run(argv)
    return out + err + f"exit code: {code}\n"


def test_committed_raw_results_equal_a_fresh_run_byte_for_byte():
    # README numbers come from these files (docs/RESULTS.md); a drift here is a stale number
    stale = [
        "check",
        EXAMPLES,
        "--prompt",
        BAD / "prompt.md",
        "--recordings",
        EXAMPLES / "recordings",
    ]
    pinned = {
        "results/20261217-demo/check-good.txt": ["check", EXAMPLES],
        "results/20261217-demo/check-bad-prompt.txt": ["check", BAD],
        "results/20261217-demo/check-stale.txt": stale,
    }
    for rel, argv in pinned.items():
        path = ROOT / rel
        if path.exists():
            assert path.read_text() == raw_output(argv), rel


def test_demo_svg_shows_the_real_output_of_the_red_example():
    svg = (ROOT / "docs" / "demo.svg").read_text()
    shown = [html.unescape(t) for t in re.findall(r"<text[^>]*>(.*?)</text>", svg)]
    assert shown == [
        "$ prompt-regression check examples/bad-prompt",
        *raw_output(["check", BAD]).splitlines(),
    ]
    assert "recordings made by: fake" in shown  # the picture says the recordings are fake
