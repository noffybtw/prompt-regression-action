"""Case file loader (JSON). The schema is the documented subset of agent-eval-harness cases.

File shape:
  {"model": "<model id>", "cases": [{"id": "...", "input": "...", "checks": [{"contains": "..."}]}]}

Every problem becomes one CaseError with a one-line message; nothing in here raises anything else.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from re import _constants, _parser  # stdlib regex parser (Python 3.11+), used by the guard below
from typing import Any

ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
# fields of an agent-eval-harness case that this tool accepts and ignores
IGNORED_CASE_KEYS = {"rubric", "human", "tags", "description"}
SCHEMA_KEYWORDS = {"type", "required", "properties", "items", "enum"}
SCHEMA_TYPES = {"object", "array", "string", "number", "integer", "boolean", "null"}
REPEATS = {_constants.MAX_REPEAT, _constants.MIN_REPEAT, _constants.POSSESSIVE_REPEAT}
MAX_CASES = 500


class CaseError(Exception):
    """A case file problem, worded as one line."""


@dataclass(frozen=True)
class Check:
    name: str
    arg: Any


@dataclass(frozen=True)
class Case:
    id: str
    input: str
    checks: tuple[Check, ...]


@dataclass(frozen=True)
class Suite:
    model: str
    cases: tuple[Case, ...]


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict:
    out: dict = {}
    for key, value in pairs:
        if key in out:
            raise CaseError(f"duplicate key {key!r} in the JSON object")
        out[key] = value
    return out


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _children(value: Any):
    """The sub-patterns inside one node argument of a parsed regex."""
    if isinstance(value, _parser.SubPattern):
        yield value
    elif isinstance(value, (tuple, list)):
        for item in value:
            yield from _children(item)


def nested_repeat(pattern: str) -> bool:
    """True when a repeat that can match more than once holds another such repeat, at any depth.

    That shape backtracks exponentially, as in (a+)+, ((a+))+, (a{1,5})+ or (?:a*)*. Other slow
    patterns (overlapping alternatives such as (a|aa)+) are not detected.
    """

    def walk(sub: _parser.SubPattern, inside: bool) -> bool:
        for op, av in sub.data:
            many = op in REPEATS and av[1] > 1
            if many and inside:
                return True
            if any(walk(child, inside or many) for child in _children(av)):
                return True
        return False

    return walk(_parser.parse(pattern), False)


def _check_type(kind: Any, where: str) -> None:
    names = kind if isinstance(kind, list) else [kind]
    if not names or not all(isinstance(n, str) and n in SCHEMA_TYPES for n in names):
        raise CaseError(
            f"{where}: json_schema 'type' must be one of {sorted(SCHEMA_TYPES)} "
            "or a non-empty list of them"
        )


def _check_schema(schema: Any, where: str) -> None:
    if not isinstance(schema, dict):
        raise CaseError(f"{where}: a json_schema must be an object")
    unknown = sorted(set(schema) - SCHEMA_KEYWORDS)
    if unknown:
        raise CaseError(
            f"{where}: json_schema keyword {unknown[0]!r} is not supported "
            f"(supported: {', '.join(sorted(SCHEMA_KEYWORDS))})"
        )
    if "type" in schema:
        _check_type(schema["type"], where)
    required = schema.get("required", [])
    if not isinstance(required, list) or not all(isinstance(k, str) for k in required):
        raise CaseError(f"{where}: json_schema 'required' must be a list of strings")
    if "enum" in schema and not (isinstance(schema["enum"], list) and schema["enum"]):
        raise CaseError(f"{where}: json_schema 'enum' must be a non-empty list")
    props = schema.get("properties", {})
    if not isinstance(props, dict):
        raise CaseError(f"{where}: json_schema 'properties' must be an object")
    for name, sub in props.items():
        _check_schema(sub, f"{where}.{name}")
    if "items" in schema:
        _check_schema(schema["items"], f"{where}[]")


def _make_check(raw: Any, where: str, grader_names: set[str]) -> Check:
    if not isinstance(raw, dict) or len(raw) != 1:
        raise CaseError(f"{where}: a check must be an object with exactly one grader name")
    ((name, arg),) = raw.items()
    if name not in grader_names:
        raise CaseError(
            f"{where}: unknown grader {name!r} (known: {', '.join(sorted(grader_names))})"
        )
    if name in ("contains", "forbid"):
        if not isinstance(arg, str) or not arg:
            raise CaseError(f"{where}: {name} needs a non-empty string")
    elif name == "regex":
        if not isinstance(arg, str) or not arg:
            raise CaseError(f"{where}: regex needs a non-empty string")
        try:
            re.compile(arg)
            nested = nested_repeat(arg)
        except re.error as exc:
            raise CaseError(f"{where}: regex does not compile: {exc}") from exc
        except RecursionError as exc:
            raise CaseError(f"{where}: regex is nested too deep") from exc
        if nested:
            raise CaseError(f"{where}: regex repeats a group that holds a repeat (refused)")
    elif name in ("max_length", "max_lines"):
        if not _is_int(arg) or arg < 1:
            raise CaseError(f"{where}: {name} needs a whole number of at least 1")
    elif name == "json_schema":
        _check_schema(arg, where)
    return Check(name, arg)


def parse_suite(text: str, grader_names: set[str]) -> Suite:
    try:
        data = json.loads(text, object_pairs_hook=_no_duplicate_keys)
    except json.JSONDecodeError as exc:
        raise CaseError(
            f"not valid JSON (line {exc.lineno}, column {exc.colno}): {exc.msg}"
        ) from exc
    except RecursionError as exc:
        raise CaseError("not valid JSON: nested too deep") from exc
    except ValueError as exc:  # an integer longer than Python reads (int_max_str_digits)
        raise CaseError(f"not valid JSON: {str(exc).split(':')[0]}") from exc
    if not isinstance(data, dict):
        raise CaseError("the top level must be an object with 'model' and 'cases'")
    unknown = sorted(set(data) - {"model", "cases", "suite"})
    if unknown:
        raise CaseError(f"unknown top-level field {unknown[0]!r}")
    model = data.get("model")
    if not isinstance(model, str) or not model.strip():
        raise CaseError("missing field 'model' (a non-empty string)")
    cases = data.get("cases")
    if not isinstance(cases, list) or not cases:
        raise CaseError("missing field 'cases' (a non-empty list)")
    if len(cases) > MAX_CASES:
        raise CaseError(f"too many cases ({len(cases)}, the limit is {MAX_CASES})")
    seen: set[str] = set()
    out: list[Case] = []
    for index, raw in enumerate(cases):
        if not isinstance(raw, dict):
            raise CaseError(f"case #{index + 1}: must be an object")
        cid = raw.get("id")
        label = f"case #{index + 1}" if not isinstance(cid, str) else f"case {cid!r}"
        if not isinstance(cid, str) or not ID_RE.fullmatch(cid):
            raise CaseError(f"{label}: missing or invalid field 'id' (letters, digits, . _ -)")
        if cid in seen:
            raise CaseError(f"duplicate case id {cid!r}")
        seen.add(cid)
        extra = sorted(set(raw) - {"id", "input", "checks"} - IGNORED_CASE_KEYS)
        if extra:
            raise CaseError(f"{label}: unknown field {extra[0]!r}")
        text_in = raw.get("input")
        if not isinstance(text_in, str) or not text_in.strip():
            raise CaseError(f"{label}: missing field 'input' (a non-empty string)")
        checks = raw.get("checks")
        if not isinstance(checks, list) or not checks:
            raise CaseError(f"{label}: missing field 'checks' (a non-empty list)")
        parsed = tuple(
            _make_check(c, f"{label} check #{i + 1}", grader_names) for i, c in enumerate(checks)
        )
        out.append(Case(cid, text_in, parsed))
    return Suite(model.strip(), tuple(out))


def load_suite(path: Path, grader_names: set[str]) -> Suite:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise CaseError(f"cannot read {path.name}: {type(exc).__name__}") from exc
    except UnicodeDecodeError as exc:
        raise CaseError(f"{path.name} is not UTF-8 text") from exc
    try:
        return parse_suite(text, grader_names)
    except CaseError as exc:
        raise CaseError(f"{path.name}: {exc}") from exc
