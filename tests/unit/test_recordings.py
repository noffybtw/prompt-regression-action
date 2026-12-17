"""Recording keys, files and the masking applied when one is written."""

from __future__ import annotations

import hashlib
import json

import pytest

from prompt_regression.recordings import (
    RecordingError,
    load_recording,
    recording_key,
    scrub,
    write_recording,
)


def test_key_is_the_documented_sha256_of_model_prompt_and_input():
    payload = json.dumps(["m", "P\n", "hello"], ensure_ascii=False, separators=(",", ":"))
    assert recording_key("m", "P\n", "hello") == hashlib.sha256(payload.encode()).hexdigest()


def test_key_changes_with_model_prompt_and_input_and_ignores_crlf():
    base = recording_key("m", "Answer in JSON.\n", "hello")
    assert recording_key("n", "Answer in JSON.\n", "hello") != base
    assert recording_key("m", "Answer in prose.\n", "hello") != base
    assert recording_key("m", "Answer in JSON.\n", "hello!") != base
    assert recording_key("m", "Answer in JSON.\r\n", "hello") == base
    # no ambiguity between fields: moving text from the prompt to the input changes the key
    assert recording_key("m", "ab", "c") != recording_key("m", "a", "bc")


def test_scrub_replaces_ids_and_masks_every_email_at_any_depth():
    raw = {"session_id": "real-1", "n": [{"uuid": "real-2", "t": "mail jane@example.com now"}]}
    out = scrub(raw)
    assert out["session_id"] == "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeee1"
    assert out["n"][0]["uuid"] == "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeee2"
    assert out["n"][0]["t"] == "mail <email> now"
    assert raw["session_id"] == "real-1"  # the input is not changed
    assert scrub({"session_id": None}) == {"session_id": None}


def test_scrub_masks_keys_too_without_losing_an_entry():
    raw = {
        "session_id": "real-1",
        "modelUsage": {"m": 1, "Jane@Example.com": 2, "jane@example.com": 3},
        "by_session": {"real-1": {"note": "jane@example.com"}},
    }
    out = scrub(raw)
    assert out["modelUsage"] == {"m": 1, "<email>": 2, "<email>#2": 3}
    assert out["by_session"] == {"aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeee1": {"note": "<email>"}}
    assert "@" not in json.dumps(out) and "real-1" not in json.dumps(out)


def test_write_then_load_round_trip_and_overwrite(tmp_path):
    key = recording_key("m", "p", "i")
    record = {"digest": key, "provider": "fake", "output": "one"}
    path = write_recording(tmp_path / "rec", record)
    assert path.name == f"{key}.json"
    assert load_recording(tmp_path / "rec", key)["output"] == "one"
    write_recording(tmp_path / "rec", {**record, "output": "two"})
    assert load_recording(tmp_path / "rec", key)["output"] == "two"
    assert load_recording(tmp_path / "rec", recording_key("m", "p", "other")) is None


@pytest.mark.parametrize(
    "content",
    ["not json", "[]", '{"digest": "wrong", "provider": "fake", "output": "x"}', '{"output": 3}'],
)
def test_an_unusable_recording_is_an_error_line_not_a_miss(tmp_path, content):
    key = recording_key("m", "p", "i")
    (tmp_path / f"{key}.json").write_text(content, encoding="utf-8")
    with pytest.raises(RecordingError) as info:
        load_recording(tmp_path, key)
    assert "\n" not in str(info.value)


def test_a_malformed_key_is_refused_so_the_name_cannot_leave_the_folder(tmp_path):
    with pytest.raises(RecordingError):
        write_recording(tmp_path, {"digest": "../../x", "provider": "fake", "output": "x"})
