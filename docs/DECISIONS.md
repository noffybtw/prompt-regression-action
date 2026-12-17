# Decisions

## Cases are JSON, not YAML
The card allowed a YAML subset with a tiny loader, or JSON "if the loader would grow". A YAML
subset needs a parser for quoting, nesting, multi-line strings and list-of-mappings, and a
bug in it silently changes a case. `json.load` is in the standard library, rejects what it
cannot read with a line and column, and nothing else is needed. The price is that JSON has
no comments. The case schema is the documented subset of agent-eval-harness, written in JSON:

| Field | Meaning |
|---|---|
| `model` (top level) | model id; part of the recording key and passed to `--model` when recording |
| `cases[].id` | letters, digits, `.`, `_`, `-`; unique |
| `cases[].input` | the user message sent with the prompt |
| `cases[].checks[]` | objects with one grader each: `contains`, `forbid`, `regex`, `max_length`, `max_lines`, `json_schema` |
| `rubric`, `human`, `tags`, `description` | accepted and ignored (they exist in agent-eval-harness cases) |

Any other field, an unknown grader name, a duplicate id or a duplicate JSON key is refused: one
error line on standard error, exit code two, no traceback. Checks are not part of the recording
key, so a check can be tightened or corrected without recording again. The live run used this once:
`late-parcel` allowed only `normal` urgency, the model answered `high` for a parcel a week late,
a fair reading of the input and one of the values the prompt allows; the case was stricter than
the prompt, so it now allows `normal` or `high` (docs/LIVE.md).

## Recording key
`key = sha256(JSON array [model, prompt text, case input])`, UTF-8, compact separators,
`ensure_ascii` off, CRLF in the prompt read as LF. The array form has no ambiguity between the
fields (moving text from the prompt to the input changes the key). A recording is the file
`recordings/<key>.json` with `digest` (the key again), `case_id`, `model` (requested), `reported_model` (from
`modelUsage` of the envelope: the requested model when it is a key there, else the only key, else
the sorted list of keys; the requested model when `modelUsage` is empty), `provider`, `ts`,
`project`, `output` and, for the CLI provider, the masked `envelope`. `check` prints one line
`recordings made by: <providers>` (`none` when no recording was found), and the summary says the same. A missing recording is a miss: the case is `stale`, the run exits one and
prints "recordings stale, run `prompt-regression record` locally ...". A recording file that exists
but cannot be read is an input error (exit code two), not a miss and not a pass.

## Exit codes
Zero: every case passed. One: a case failed a grader, a case is stale, or `record` stopped (cap,
dead CLI). Two: bad input (case file, prompt, baseline, unreadable recording, missing folder).

## What is graded
Rule graders only, on the recorded text. `contains` and `forbid` ignore case; `regex` is
`re.search`; `max_length` counts characters; `json_schema` parses the whole output as JSON (a
single code fence around it is accepted when it is untagged or tagged `json`, a fence of another
language is not; `NaN` and `Infinity` are not) and checks the subset `type` (one name or a list of
names, any of which may match), `required`, `properties`, `items`, `enum`. `enum` compares as JSON
does: `true` is not `1` and `1` is not `true`, at any depth. There is no judge: a judge needs a
live call, which would put the model back into CI.

A regex check is refused on load when a repeat that can match more than once (`*`, `+`, `{m,n}`
with a maximum above one) holds another such repeat anywhere in its body, through any number of
capturing or non-capturing groups: `(a+)+`, `((a+))+`, `(a{1,5})+`, `(?:(?:a+))+`. The loader
walks the parse tree of the standard library's `re._parser` (internal, present from Python 3.11
on; a test pins that it imports). Overlapping alternatives such as `(a|aa)+` are slow too and are
not detected; there is no time limit, case files are trusted input.

## Recording providers
- `fake`: a deterministic keyword triage that follows the output instruction of the prompt (the
  answer is JSON when the prompt text mentions JSON, a plain sentence otherwise). It exists for
  the tests and for recording without a model; the committed examples hold the live `claude-cli`
  recordings of docs/LIVE.md. Its recordings carry `"provider": "fake"` and the summary says
  who made the recordings. A real provider replaces a fake recording of the same key; the fake
  provider never replaces a real recording, not even with `--force` (the case is kept, and
  `--force` prints one line per such case on standard error). `record` has no default provider:
  it needs `--provider claude-cli` or `--provider fake`, so a forgotten flag is an error, never a
  silent fake recording.
- `claude-cli`: `claude -p` with the flags of the portfolio conventions (tools off, no MCP, no
  settings files, no session file, fresh empty working directory), the prompt text as
  `--system-prompt`, the case input on stdin. Tests use an injected runner.

## Live-call budget
`results/<run>/calls.jsonl` holds one line per counted call (`call`, `retry`, `preflight`).
The count and the append happen under one `flock`, before the process starts, so call number
cap plus one is refused and a missing binary still costs its one counted call. The cap is
thirty: `--budget` may lower it, a value above thirty or below one is refused (exit code two).
`--calls` has no default and is required with `--provider claude-cli` and for `preflight`, so a
forgotten flag or another working directory cannot start a fresh counter. The cap is per counter
file and is not stored in it: two different `--calls` files allow thirty calls each, which is why
docs/LIVE.md uses one file for every command. A timeout or an unreadable reply gets one retry, which is counted. An error envelope
(`is_error` true, whatever `subtype` says) or a binary that cannot start stops the recording; the
cases already recorded stay, the rest are missing, and running `record` again continues.

## Masking at write time
A recording is masked when it is written: `session_id` and `uuid` values become fixed
placeholders, and every e-mail address in any string becomes `<email>`, object keys included (the
CLI can pass the account e-mail to the model, and an answer can quote it). A key equal to a raw
`session_id` or `uuid` value of the same record becomes that value's placeholder; two keys of one
object that mask to the same text are kept apart as `<email>`, `<email>#2`. Raw id values that
appear inside other strings (not as a `session_id` / `uuid` value or a key) are not replaced. A test proves that invented raw values
never reach any file of a recording run.

## The red example
The card asked for a real red pull request kept open. The publishing tool refuses an open pull
request, so instead the self-test workflow runs the action twice: on `examples/` (must pass) and
on `examples/bad-prompt/` (a prompt that dropped "answer in JSON", with its own recordings) with
`continue-on-error: true`; a last step asserts that the first run passed with output `result`
`pass`, that the second run failed with output `result` `fail`, and that its summary names the
failing case and lists it as regressed against the first run.

## Workflows
`pull_request` and `push` to main only, `permissions: contents: read`, no secrets, checkout
pinned by SHA with `persist-credentials: false`. The self-test uses the Python of the runner
image (`python3`, no setup step). The test workflow pins `actions/setup-python` by the SHA already
written in the template workflow and in CONVENTIONS section 6 of the portfolio, so `pip` works as
in the other repositories. Inputs reach the shell only through `env:`, never inside the script.

## Dependencies
None at runtime. Dev: pytest, pytest-socket (tests are offline by force), ruff.

## No author field in the metadata files
`pyproject.toml` and `action.yml` carry no author name; the name is in LICENSE, in the README
and in the commit objects, which is where the portfolio privacy check expects it.
