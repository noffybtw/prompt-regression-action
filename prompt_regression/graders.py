"""Graders: pure functions of the recorded output text. None of them raises on any text."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from typing import Any

from .cases import Check

FENCE = re.compile(r"\A```(?:json)?[ \t]*\n(.*)\n```\Z", re.DOTALL)
TYPE_CHECKS: dict[str, Callable[[Any], bool]] = {
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
    "string": lambda v: isinstance(v, str),
    "boolean": lambda v: isinstance(v, bool),
    "null": lambda v: v is None,
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
}


def _reject_constant(name: str) -> Any:
    raise ValueError(name)


def parse_json_output(text: str) -> Any:
    """The whole output as one JSON value; a single json code fence around it is accepted."""
    body = text.strip()
    fenced = FENCE.match(body)
    if fenced:
        body = fenced.group(1).strip()
    return json.loads(body, parse_constant=_reject_constant)


def same_value(a: Any, b: Any) -> bool:
    """JSON equality: true and 1 differ (Python's == says they are equal), at any depth."""
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(map(same_value, a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(same_value(a[k], b[k]) for k in a)
    return a == b


def schema_problem(value: Any, schema: dict, path: str = "$") -> str | None:
    """First mismatch of value against the schema subset, or None."""
    kind = schema.get("type")
    kinds = kind if isinstance(kind, list) else [kind] if kind is not None else []
    if kinds and not any(TYPE_CHECKS[k](value) for k in kinds):
        return f"{path}: expected {' or '.join(kinds)}"
    if "enum" in schema and not any(same_value(value, e) for e in schema["enum"]):
        return f"{path}: not one of the allowed values"
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                return f"{path}: missing required field {key!r}"
        for key, sub in schema.get("properties", {}).items():
            if key in value:
                found = schema_problem(value[key], sub, f"{path}.{key}")
                if found:
                    return found
    if isinstance(value, list) and "items" in schema:
        for index, item in enumerate(value):
            found = schema_problem(item, schema["items"], f"{path}[{index}]")
            if found:
                return found
    return None


def _contains(text: str, arg: str) -> str | None:
    return None if arg.casefold() in text.casefold() else f"output does not contain {arg!r}"


def _forbid(text: str, arg: str) -> str | None:
    return f"output contains forbidden text {arg!r}" if arg.casefold() in text.casefold() else None


def _regex(text: str, arg: str) -> str | None:
    return None if re.search(arg, text) else f"output does not match /{arg}/"


def _max_length(text: str, arg: int) -> str | None:
    return None if len(text) <= arg else f"output is {len(text)} characters, the limit is {arg}"


def _max_lines(text: str, arg: int) -> str | None:
    count = len(text.strip().splitlines())
    return None if count <= arg else f"output is {count} lines, the limit is {arg}"


def _json_schema(text: str, arg: dict) -> str | None:
    try:
        value = parse_json_output(text)
    except (ValueError, RecursionError):
        return "output is not valid JSON"
    found = schema_problem(value, arg)
    return f"json_schema: {found}" if found else None


GRADERS: dict[str, Callable[[str, Any], str | None]] = {
    "contains": _contains,
    "forbid": _forbid,
    "regex": _regex,
    "max_length": _max_length,
    "max_lines": _max_lines,
    "json_schema": _json_schema,
}


def grade(output: str, checks: tuple[Check, ...]) -> list[str]:
    """One message per failed check, in the order of the checks; empty means the case passes."""
    failures: list[str] = []
    for check in checks:
        message = GRADERS[check.name](output, check.arg)
        if message:
            failures.append(message)
    return failures
