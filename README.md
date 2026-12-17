# prompt-regression-action - fail a pull request when a prompt change breaks a case

![demo](docs/demo.svg)

## What it does
A team keeps the prompt of an LLM feature in the repository. Someone edits one sentence, the
tests stay green, and the answers quietly change format or lose a fact. This action keeps a few
example inputs next to the prompt (cases), stores what the model answered for each one
(recordings), and on every pull request grades the recorded answers against rules: must contain,
must not contain, regex, JSON schema, maximum length. If the prompt changed and the answers were
not recorded again, it fails and says how to record them. The result is a table in the job summary.

CI needs no API key and makes no model call: it only reads files. Recording is a local command.

## Usage
```yaml
name: prompt-regression
on:
  pull_request:
permissions:
  contents: read
jobs:
  prompts:
    runs-on: ubuntu-24.04
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with: { persist-credentials: false }
      - uses: noffybtw/prompt-regression-action@main
        with:
          path: prompts/triage      # folder with prompt.md, cases.json, recordings/
```
Pin the action to a commit SHA instead of `main` once you depend on it. The folder layout is
shown in [examples/](examples/): `prompt.md` (the prompt, used as the system prompt),
`cases.json` ([docs/DECISIONS.md](docs/DECISIONS.md) says why JSON), `recordings/` (one file per
case, named by its key). To record locally: clone this repository, `pip install -e .`, then
`prompt-regression record prompts/triage --provider claude-cli --calls results/calls.jsonl`, and
commit the new files. `record` has no default provider, a live provider needs the `--calls`
counter file, and `--budget` is refused above the hard cap of thirty counted calls per counter file.

### Inputs and outputs
| Input | Default | Meaning |
|---|---|---|
| `path` | `prompt-regression` | folder with `prompt.md`, `cases.json`, `recordings/` |
| `prompt`, `cases`, `recordings` | empty | override one of the three paths |
| `baseline` | empty | results file of the base branch (the `results-file` output of an earlier run); the summary then lists regressed, fixed, new and removed cases |
| `results-file` | a temp file | where this run's results are written (JSON) |
| `summary-file` | a temp file | where the Markdown summary is also written, besides the job summary |

| Output | Meaning |
|---|---|
| `result` | `pass`, `fail` or `stale` |
| `passed`, `failed`, `stale` | case counts |
| `results-file`, `summary-file` | the two file paths |

The step fails (non-zero exit) when any case failed a grader or has no recording; a bad case file
fails it too, with one error line.

## Architecture
```mermaid
flowchart LR
  PR[pull request] --> ACT[composite action]
  ACT --> K[key = hash of model + prompt + case input]
  K -->|hit| REC[recorded output]
  K -->|miss| STALE[fail: recordings stale, run 'record' locally]
  REC --> GR[graders: contains / regex / json schema / max length]
  GR --> CMP[compare with base branch results]
  CMP --> SUM[job summary table] --> EXIT[exit code]
```
`action.yml` is a composite action that runs one stdlib Python package, `prompt_regression/`
(cases, recordings, graders, compare, summary, cli). No model is called in CI: the key lookup,
the graders, the comparison and the summary are plain code. A model is used only by the local
`record` command, through the Claude Code CLI.

## Key decisions
| Decision | Options considered | Why this one | Trade-off |
|---|---|---|---|
| Grade recorded outputs, never call a model in CI | a live call per pull request; hand-written mock answers | no API key in CI, a fork PR has nothing to steal, the run is deterministic | answers are only as fresh as the last `record`; an edited prompt fails until it is recorded again |
| Key = sha256 of model + prompt text + case input; a miss fails | key by case id; a fuzzy match on the prompt | any change that can change the answer must invalidate it, and a miss must never read as a pass | a whitespace edit of the prompt makes every case stale (CRLF is read as LF); a change outside the key (temperature, retrieved documents) is not seen |
| Composite action around a stdlib Python package | a JavaScript action; a Docker action | no build step, no `node_modules`, nothing to install in CI | needs `python3` on the runner (hosted Ubuntu images have it) |
| Cases in JSON | YAML with a small loader; PyYAML | zero runtime dependency and the simplest loader that works | no comments in the case file; agent-eval-harness YAML cases must be converted |
| Rule graders only | an LLM judge | free, reproducible, no live call in CI | cannot grade tone or meaning; a rule checks form and facts |
| The red example is a self-test workflow, not an open pull request | a long-lived `demo/bad-prompt` PR | the workflow runs the action on a prompt that dropped "answer in JSON" and asserts that it fails and names the case; it is re-checked on every push | the red run is visible in the Actions log, not as a pull request |

Longer notes: [docs/DECISIONS.md](docs/DECISIONS.md).

## How quality is checked
- Tests: unit and contract (the claude CLI provider against an injected runner and synthetic envelopes), run with `pytest`; 155 tests passed [R1]
- Bad samples (tests/): a prompt edit that drops "answer in JSON" and is recorded again fails the schema grader (tests/unit/test_check.py); a prompt change without new recordings is stale and fails, never passes (same file); a case file with a duplicate id is one error line (tests/unit/test_cases.py, input in tests/bad_samples/)
- Pinned output: the raw check outputs in results/ and the picture docs/demo.svg must equal a fresh run byte for byte; the committed recordings must be the live `claude-cli` ones for every key of the prompt and cases, and recording again with the fake provider must change none of them; the fake provider writes the same files under different hash seeds
- Example, live recordings (claude-sonnet-5-5 through the Claude Code CLI, once per case, docs/LIVE.md): the good prompt passed 9/10 [R8] on the first check; `late-parcel` was stricter than the prompt and now also allows urgency `high`, and the re-check of the same recordings passes 10/10 [R9] (exit code 0 [R4]). The same cases with the bad prompt pass 2/10 [R10] (exit code 1 [R5]). An edited prompt whose recordings were not refreshed is stale and exits with code 1 [R6]. The recording run used 21 [R11] of the thirty counted calls, no retry, after a preflight that printed `preflight ok`
- Cost and latency: no row. Each recording keeps the CLI envelope; its cost field is the API-equivalent figure reported by the Claude Code CLI, not money paid under the subscription
- CI: GitHub Actions, lint and tests, and a self-test workflow that runs the action on both example folders; offline, no secrets

## Failure modes and limits
- One live run (docs/LIVE.md): claude-sonnet-5-5 through the Claude Code CLI under a subscription, one answer per case and prompt version, so the spread between runs is not measured and a green check says the recorded answer passes, not that the next one would. One check was too strict for a fair answer and was widened after the first check (`late-parcel`, docs/DECISIONS.md); both counts are kept.
- The `claude-cli` provider ran live once and saw only success envelopes. Error envelopes, timeouts, retries, the cap stop and a missing binary were not seen live: their tests use an injected runner and synthetic envelopes. The system text (the prompt) goes on the command line and is visible in the process list. Every e-mail address in a stored recording, in values and in object keys, is masked as `<email>`, because the CLI can pass the account e-mail to the model; the live answers held no address (the `grep` step of docs/LIVE.md). Other personal data in an answer is not detected.
- The action and both workflows were not run on a GitHub runner (no GitHub call was made): the pinned action SHAs, `github.action_path`, composite outputs next to `continue-on-error` and the self-test assertions are checked as text by tests only, and the action run time is not known yet (it will be on the Actions page).
- The job summary table writes a backslash as `/` so a cell cannot break the Markdown: the regex `\s` shows as `/s` there (results/live/bad-summary.md); the command output keeps the backslash.
- The key covers model, prompt text and case input only. Temperature, tools, retrieved context and the CLI version are not part of it. A model that answers differently each time is recorded once per key, so a green run says the recorded answer passes, not that every future answer would.
- Comparison with the base branch uses a results file you give it; the action does not fetch the base branch. A case removed in the pull request is listed as removed and does not fail the run.
- `json_schema` supports `type` (one type name or a list of them), `required`, `properties`, `items` and `enum` only; an unknown keyword is refused, and `enum` keeps `true` apart from the number one. A regex in which a repeat that can match more than once (`*`, `+`, `{m,n}`) holds another such repeat, at any depth of groups, is refused: `(a+)+`, `((a+))+`, `(a{m,n})+`, `(?:a*)*`. The guard walks the pattern parsed by the standard library's internal `re._parser`, so it needs Python 3.11 or newer. Other slow patterns are not refused, for example overlapping alternatives such as `(a|aa)+$`, and a regex has no time limit: case files are trusted input.
- Recordings are trusted input too: a hand-written recording file with the right `digest` passes, and its `provider` field is not verified.
- `record` uses file locks and is POSIX only; `check` has no such need. The package is not published to PyPI.
- Tests ran on Linux with Python 3.12 only; no macOS, Windows or other Python version was tried.
- The mermaid block and docs/demo.svg were not rendered by GitHub: the svg is checked as text by a test that compares it with a fresh run of the red example, and the mermaid block was only read.
- Sample size: ten cases and two prompt versions. A suite this small moves by whole cases.

## Run it
`pip install -e . && prompt-regression check examples` (offline; the second command, `prompt-regression check examples/bad-prompt`, is the red example and exits non-zero naming the failing cases). Record again with the fake provider: `prompt-regression record examples --provider fake` keeps the committed live recordings as they are (`record` has no default provider; the fake one never replaces a real recording, not even with `--force`). Live, optional, counts toward the cap: see [docs/LIVE.md](docs/LIVE.md).

## Stack
- Python standard library only at runtime
- pytest, pytest-socket, ruff - dev only (tests offline by force, lint and format)

## How this was built
Designed and reviewed by Yaroslav Kostyk; code written with Claude Code agents under review (see commit trailers).

## License
MIT
