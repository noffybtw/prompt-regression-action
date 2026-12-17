"""Recorded model outputs, one JSON file per key, and the masking applied when one is written.

key = sha256 of the JSON array [model, prompt text, case input] (UTF-8, ensure_ascii off,
compact separators; CRLF in the prompt text is read as LF). A different model, prompt or input
gives a different key, so an edited prompt finds no recording and the check fails as stale.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

PROJECT = "prompt-regression-action"
PLACEHOLDERS = {
    "session_id": "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeee1",
    "uuid": "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeee2",
}
# the CLI passes the login e-mail of the account to the model, and an answer can quote it
EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}")
EMAIL_PLACEHOLDER = "<email>"
KEY_RE = re.compile(r"[0-9a-f]{64}")


class RecordingError(Exception):
    """A recording file that exists but cannot be used, worded as one line."""


def normalise_prompt(text: str) -> str:
    return text.replace("\r\n", "\n")


def recording_key(model: str, prompt: str, case_input: str) -> str:
    payload = json.dumps(
        [model, normalise_prompt(prompt), case_input], ensure_ascii=False, separators=(",", ":")
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _raw_ids(value: Any, found: dict[str, str]) -> dict[str, str]:
    """{raw session_id / uuid value: its placeholder}, collected at any depth."""
    if isinstance(value, list):
        for v in value:
            _raw_ids(v, found)
    elif isinstance(value, dict):
        for k, v in value.items():
            if k in PLACEHOLDERS and isinstance(v, str):
                found[v] = PLACEHOLDERS[k]
            _raw_ids(v, found)
    return found


def _mask_key(key: Any, ids: dict[str, str], taken: dict) -> Any:
    if not isinstance(key, str):
        return key
    name = base = ids.get(key) or EMAIL.sub(EMAIL_PLACEHOLDER, key)
    n = 1
    while name in taken:  # two masked keys of one object must not overwrite each other
        n += 1
        name = f"{base}#{n}"
    return name


def _scrub(value: Any, ids: dict[str, str]) -> Any:
    if isinstance(value, str):
        return EMAIL.sub(EMAIL_PLACEHOLDER, value)
    if isinstance(value, list):
        return [_scrub(v, ids) for v in value]
    if isinstance(value, dict):
        out: dict = {}
        for k, v in value.items():
            out[_mask_key(k, ids, out)] = (
                PLACEHOLDERS[k] if k in PLACEHOLDERS and v is not None else _scrub(v, ids)
            )
        return out
    return value


def scrub(value: Any) -> Any:
    """A copy with session_id / uuid values replaced and every e-mail address masked, any depth.

    Object keys are masked too: an e-mail address in a key becomes `<email>`, and a key equal
    to a raw session_id / uuid value of the same record becomes that value's placeholder.
    """
    return _scrub(value, _raw_ids(value, {}))


def recording_path(directory: Path, key: str) -> Path:
    return directory / f"{key}.json"


def load_recording(directory: Path, key: str) -> dict | None:
    """The recording for key, None when there is none; RecordingError when the file is unusable."""
    path = recording_path(directory, key)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise RecordingError(
            f"recording {path.name[:12]}... cannot be read: {type(exc).__name__}"
        ) from exc
    if (
        not isinstance(data, dict)
        or data.get("digest") != key
        or not isinstance(data.get("output"), str)
    ):
        raise RecordingError(
            f"recording {path.name[:12]}... has no 'output' text or a wrong 'digest'"
        )
    provider = data.get("provider")
    if not isinstance(provider, str) or not provider:
        raise RecordingError(f"recording {path.name[:12]}... has no 'provider'")
    return data


def write_recording(directory: Path, record: dict) -> Path:
    """Write one recording (overwrites the file of the same key), masked at write time."""
    key = record["digest"]
    if not KEY_RE.fullmatch(key):
        raise RecordingError("refusing to write a recording with a malformed key")
    directory.mkdir(parents=True, exist_ok=True)
    path = recording_path(directory, key)
    path.write_text(
        json.dumps(scrub(record), indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return path
