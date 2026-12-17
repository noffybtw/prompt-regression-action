"""Case file loading: every bad file is one CaseError line, never a traceback."""

from __future__ import annotations

import copy
import json
import sys

import pytest

from prompt_regression.cases import CaseError, load_suite, nested_repeat, parse_suite
from prompt_regression.graders import GRADERS
from tests.helpers import BAD, CASES, run

NAMES = set(GRADERS)


def parse(data) -> object:
    return parse_suite(data if isinstance(data, str) else json.dumps(data), NAMES)


def broken(mutate):
    data = copy.deepcopy(CASES)
    mutate(data)
    return data


def test_valid_suite_loads_with_checks_in_order():
    suite = parse(CASES)
    assert suite.model == "test-model"
    assert [c.id for c in suite.cases] == ["double-charge", "thanks"]
    assert [k.name for k in suite.cases[0].checks] == ["json_schema", "max_length"]


def test_bad_sample_duplicate_id_is_one_error_line_and_exit_two(tmp_path):
    # the card's bad sample (3): a case file with a duplicate id fails validation
    (tmp_path / "prompt.md").write_text("Answer in JSON.\n", encoding="utf-8")
    (tmp_path / "cases.json").write_text((BAD / "duplicate_id.json").read_text(), encoding="utf-8")
    code, out, err = run(["check", tmp_path])
    assert code == 2
    assert out == ""
    assert err.count("\n") == 1 and "duplicate case id 'same-id'" in err
    assert "Traceback" not in err


def test_unknown_grader_name_names_the_grader_and_the_known_ones():
    data = broken(lambda d: d["cases"][0]["checks"].append({"sounds_like": "x"}))
    with pytest.raises(CaseError, match=r"unknown grader 'sounds_like' \(known: contains"):
        parse(data)


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda d: d.pop("model"), "missing field 'model'"),
        (lambda d: d.update(cases=[]), "missing field 'cases'"),
        (lambda d: d["cases"][0].pop("id"), "invalid field 'id'"),
        (lambda d: d["cases"][0].pop("input"), "missing field 'input'"),
        (lambda d: d["cases"][0].pop("checks"), "missing field 'checks'"),
        (lambda d: d["cases"][0].update(speed=1), "unknown field 'speed'"),
        (lambda d: d["cases"][0]["checks"].append({"contains": ""}), "needs a non-empty string"),
        (lambda d: d["cases"][0]["checks"].append({"max_length": True}), "whole number"),
        (lambda d: d["cases"][0]["checks"].append({"regex": "("}), "does not compile"),
        (lambda d: d["cases"][0]["checks"].append({"regex": "(a+)+$"}), "repeats a group"),
        (lambda d: d["cases"][0]["checks"].append({"contains": "a", "forbid": "b"}), "exactly one"),
        (
            lambda d: d["cases"][0]["checks"].append({"json_schema": {"pattern": "x"}}),
            "keyword 'pattern' is not supported",
        ),
    ],
)
def test_a_missing_or_wrong_field_is_one_error_line(mutate, message):
    with pytest.raises(CaseError, match=message) as info:
        parse(broken(mutate))
    assert "\n" not in str(info.value)


@pytest.mark.parametrize("text", ["", "[]", "42", "{", '{"model": "m", "model": "n"}'])
def test_not_a_suite_is_a_case_error_not_a_traceback(text):
    with pytest.raises(CaseError):
        parse(text)


def test_a_duplicate_json_key_is_refused_even_when_the_rest_is_valid():
    text = json.dumps(CASES).replace('"model": "test-model"', '"model": "test-model", "model": "x"')
    with pytest.raises(CaseError, match="duplicate key 'model'"):
        parse(text)


def test_aeh_only_case_fields_are_accepted_and_ignored():
    data = broken(lambda d: d["cases"][0].update(rubric="be nice", tags=["a"], human=True))
    assert len(parse(data).cases) == 2


def test_unreadable_case_file_is_an_error_line_naming_the_file_only(tmp_path):
    (tmp_path / "prompt.md").write_text("x\n", encoding="utf-8")
    (tmp_path / "cases.json").write_bytes(b"\xff\xfe\x00")
    code, _, err = run(["check", tmp_path])
    assert code == 2 and "cases.json is not UTF-8 text" in err and str(tmp_path) not in err
    with pytest.raises(CaseError, match="cannot read missing.json"):
        load_suite(tmp_path / "missing.json", NAMES)


def check_dir(tmp_path, text):
    (tmp_path / "prompt.md").write_text("Answer in JSON.\n", encoding="utf-8")
    (tmp_path / "cases.json").write_text(text, encoding="utf-8")
    return run(["check", tmp_path])


def with_check(check) -> str:
    return json.dumps({"model": "m", "cases": [{"id": "c1", "input": "x", "checks": [check]}]})


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (with_check({"json_schema": {"type": {"x": 1}}}), "json_schema 'type' must be one of"),
        (with_check({"json_schema": {"type": ["string", 3]}}), "or a non-empty list of them"),
        (with_check({"json_schema": {"type": []}}), "or a non-empty list of them"),
        (with_check({"json_schema": {"type": ["text"]}}), "json_schema 'type' must be one of"),
        (
            '{"model":"m","cases":[{"id":"c1","input":"x","checks":[{"max_length":'
            + "9" * 5000
            + "}]}]}",
            "not valid JSON: Exceeds the limit (4300 digits) for integer string conversion",
        ),
        (with_check({"regex": "(" * 5000 + "a" + ")" * 5000}), "regex is nested too deep"),
    ],
    ids=[
        "type-object",
        "type-list-not-names",
        "type-empty-list",
        "type-unknown",
        "huge-int",
        "regex-deep",
    ],
)
def test_a_hostile_case_file_is_one_error_line_and_exit_two(tmp_path, text, message):
    code, out, err = check_dir(tmp_path, text)
    assert (code, out) == (2, "") and err.count("\n") == 1 and message in err, err
    assert "Traceback" not in err


def test_a_schema_type_may_be_a_list_of_type_names(tmp_path):
    text = with_check({"json_schema": {"type": ["string", "null"]}})
    (check,) = parse(text).cases[0].checks
    assert check.arg == {"type": ["string", "null"]}
    assert check_dir(tmp_path, text)[0] == 1  # loads; no recording yet, so stale


@pytest.mark.parametrize(
    "pattern", [r"((a+))+$", r"(a{1,5})+$", r"(?:(?:a+))+$", r"(a+)+$", r"(a*)*", r"((a+)?)+"]
)
def test_a_repeat_holding_a_repeat_is_refused_at_any_depth(pattern):
    with pytest.raises(CaseError, match="repeats a group that holds a repeat"):
        parse(with_check({"regex": pattern}))


@pytest.mark.parametrize(
    "pattern",
    [r'"urgency":\s*"high"', r"order \d+", "a|b", r"(ab)+", r"(a|aa)+$", r"(\s*x)?", r"a{1,5}b+"],
)
def test_ordinary_patterns_and_documented_misses_are_accepted(pattern):
    # (a|aa)+$ is slow too, but overlapping alternatives are not detected (README limits)
    assert parse(with_check({"regex": pattern})).cases[0].checks[0].arg == pattern


def test_the_regex_guard_uses_the_stdlib_parser_of_this_python():
    # re._parser exists from Python 3.11 on; the guard walks its parse tree
    import re._parser

    assert sys.version_info >= (3, 11) and callable(re._parser.parse)
    assert nested_repeat("(a+)+") and not nested_repeat("(a|aa)+")
