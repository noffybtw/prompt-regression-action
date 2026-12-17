"""Graders are pure functions of the recorded text."""

from __future__ import annotations

import pytest

from prompt_regression.cases import Check
from prompt_regression.graders import grade, parse_json_output, schema_problem

SCHEMA = {
    "type": "object",
    "required": ["category", "urgency"],
    "properties": {
        "category": {"type": "string", "enum": ["billing", "shipping"]},
        "urgency": {"type": "string"},
    },
}
GOOD = '{"category": "billing", "urgency": "high"}'


def failures(text, name, arg):
    return grade(text, (Check(name, arg),))


def test_contains_and_forbid_ignore_case():
    assert failures("Refund in 5 DAYS", "contains", "5 days") == []
    assert failures("Refund in 5 days", "contains", "30 days")
    assert failures("fine", "forbid", "NO QUESTIONS") == []
    assert "forbidden" in failures("no questions asked", "forbid", "No Questions")[0]


def test_regex_max_length_and_max_lines():
    assert failures("order 12", "regex", r"order \d+") == []
    assert failures("order x", "regex", r"order \d+")
    assert failures("abc", "max_length", 3) == []
    assert "4 characters" in failures("abcd", "max_length", 3)[0]
    assert failures("a\nb\n", "max_lines", 2) == []
    assert "3 lines" in failures("a\nb\nc", "max_lines", 2)[0]


def test_json_schema_accepts_a_matching_object_and_a_json_code_fence():
    assert failures(GOOD, "json_schema", SCHEMA) == []
    assert failures(f"```json\n{GOOD}\n```", "json_schema", SCHEMA) == []


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("This is about billing.", "not valid JSON"),
        ('{"category": "billing"}', "missing required field 'urgency'"),
        ('{"category": "other", "urgency": "low"}', "$.category: not one of the allowed values"),
        ('{"category": 7, "urgency": "low"}', "$.category: expected string"),
        ('["billing"]', "$: expected object"),
        ('{"category": NaN, "urgency": "low"}', "not valid JSON"),
        (f"Here you go: {GOOD}", "not valid JSON"),
    ],
)
def test_json_schema_names_what_is_wrong(text, message):
    (found,) = failures(text, "json_schema", SCHEMA)
    assert message in found


def test_schema_checks_items_recursively_and_rejects_bool_as_integer():
    schema = {"type": "array", "items": {"type": "integer"}}
    assert schema_problem([1, 2], schema) is None
    assert schema_problem([1, True], schema) == "$[1]: expected integer"


@pytest.mark.parametrize("text", ["", "\x00", "[" * 100000, "9" * 5000, '{"a":' * 5000, "é‮"])
def test_graders_never_raise_on_odd_text(text):
    checks = (
        Check("contains", "x"),
        Check("forbid", "x"),
        Check("regex", "a|b"),
        Check("max_length", 5),
        Check("max_lines", 1),
        Check("json_schema", SCHEMA),
    )
    assert isinstance(grade(text, checks), list)


def test_every_failed_check_is_reported_in_check_order():
    found = grade("nope", (Check("contains", "yes"), Check("max_length", 2), Check("forbid", "x")))
    assert len(found) == 2 and "yes" in found[0] and "characters" in found[1]


def test_bad_sample_bad_schema_grader_must_not_pass_prose():
    # the schema grader is what turns "the model stopped answering in JSON" into a red case
    assert parse_json_output(GOOD) == {"category": "billing", "urgency": "high"}
    with pytest.raises(ValueError):
        parse_json_output("The category is billing and the urgency is high.")
    assert failures("The category is billing.", "json_schema", SCHEMA)


def test_only_a_json_code_fence_is_accepted():
    (found,) = failures(f"```python\n{GOOD}\n```", "json_schema", SCHEMA)
    assert found == "output is not valid JSON"


def test_a_type_list_accepts_any_of_the_listed_types():
    schema = {"type": ["string", "null"]}
    assert schema_problem("x", schema) is None and schema_problem(None, schema) is None
    assert schema_problem(3, schema) == "$: expected string or null"


def test_enum_keeps_true_and_one_apart():
    assert schema_problem(True, {"enum": [1]}) == "$: not one of the allowed values"
    assert schema_problem(1, {"enum": [True]}) == "$: not one of the allowed values"
    assert schema_problem([True], {"enum": [[1]]}) == "$: not one of the allowed values"
    assert schema_problem(1, {"enum": [1]}) is None
    assert schema_problem(True, {"enum": [True]}) is None
    assert schema_problem({"a": [1]}, {"enum": [{"a": [1]}]}) is None
