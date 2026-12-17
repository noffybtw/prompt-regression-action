# Live recording (part two): how to replace the fake recordings with real ones

Run once, on 2026-12-17 from 07:40:46 to 07:42:20 UTC, from a clone of commit 5b14418: the commands
below as written, one after another, with the Claude Code CLI 2.1.318 (model claude-sonnet-5-5,
subscription login, not the paid API). The committed recordings in `examples/` are the ones it
wrote (`"provider": "claude-cli"`); the fake ones and their rows are in the history. The numbers
are rows R7 to R11 of [RESULTS.md](RESULTS.md) (environment E2); the raw files are in `results/live/`.

## What happened
- Step 0: `preflight ok`, one counted call.
- Step 1: ten recorded. The first `check` passed nine of ten cases: `late-parcel` failed with
  `json_schema: $.urgency: not one of the allowed values`. The model answered `"urgency":"high"` for
  "supposed to arrive on Monday ... has not changed for a week"; the case allowed only `normal`,
  while the prompt allows low, normal and high. That is the too-strict check the rules below name:
  the case now allows `normal` or `high` (both `cases.json` files, docs/DECISIONS.md says why). No
  recording went stale (checks are not part of the key) and no call was made for the re-check.
  Both counts are kept: the first check as `results/live/first-check/` (copied before anything was
  re-run), the re-check as `results/live/good-results.json` and `good-summary.md`.
- Step 2: ten recorded. The bad prompt passed two of ten cases, exit code one, as planned: eight
  answers are not valid JSON, four of them are also longer than the 300-character limit; the two
  content-only cases pass. The summary is `results/live/bad-summary.md`.
- Step 3: the `grep` printed nothing. Calls used: 21 of 30, no retry (`results/live/calls.jsonl`:
  one `preflight`, twenty `call`).
- `results/live/run-log.txt` holds the command lines and their output as they were printed.
- Each recording keeps the CLI envelope, `total_cost_usd` included: an API-equivalent figure
  reported by the CLI, not money paid under the subscription. No cost or latency row is kept.
- The action run time exists only after the first CI run on GitHub: it is on the Actions page of
  the repository and is not quoted as a number here.

The plan as it was written before the run follows unchanged, except the rule on the run time.

## Budget
One counter file for every command below, hard cap thirty counted calls. Retries count.

| Step | Calls |
|---|---|
| preflight (one call, fixed tiny prompt; first live use of the flag set from this repo) | 1 |
| `examples/` (good prompt), one call per case, ten cases | 10 |
| `examples/bad-prompt/` (bad prompt), one call per case, ten cases | 10 |
| planned | 21 |
| spare for retries | 9 |

Run the commands one after another, never two at once on the same counter file (the counter
also takes a file lock). Every live command needs `--calls` (there is no default
counter file), `--budget` above thirty is refused, and `record` has no default provider.

## Commands
```bash
pip install -e .
L=results/live
C="--calls $L/calls.jsonl --budget 30 --timeout 400"

# 0. one counted call; go on only if it prints "preflight ok"
prompt-regression preflight --provider claude-cli --calls $L/calls.jsonl --budget 30

# 1. the good prompt: replaces the fake recordings of examples/, one call per case
prompt-regression record examples --provider claude-cli $C
prompt-regression check examples --write-results $L/good-results.json --summary-file $L/good-summary.md

# 2. the bad prompt: its own prompt text, its own keys
prompt-regression record examples/bad-prompt --provider claude-cli $C
prompt-regression check examples/bad-prompt --baseline $L/good-results.json --summary-file $L/bad-summary.md

# 3. after the run: no e-mail address may be left in what will be committed (expect no output)
grep -rEl '[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\.[A-Za-z]{2,}' examples results
```

## Rules for the run
- If `record` stops (cap, error envelope, missing binary) it exits with code one, the finished
  recordings stay, and running the same command again continues with the missing ones. It
  never records twice what a real provider already recorded.
- If a step-1 case fails with the real model, the likely cause is a check that is too strict.
  Checks are not part of the key: edit `cases.json` (in both example folders, they must stay
  identical) and run `check` again, no new call is needed. Report the pass counts as they come out.
- The pass counts per prompt version go to `docs/RESULTS.md` as rows with the raw files in
  `results/live/`; the fake recordings and their rows stay in history. The action run time is not
  a row: it is on the Actions page after the first CI run on GitHub.
- Recordings are masked when they are written (`session_id`, `uuid`, every e-mail address); the
  `grep` in step 3 double-checks it.
