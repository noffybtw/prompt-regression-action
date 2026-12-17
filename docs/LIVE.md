# Live recording (part two): how to replace the fake recordings with real ones

Not run yet. Everything below is the exact plan; the committed recordings in `examples/` are
fake ones (`"provider": "fake"`) until it has been run once.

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
- The pass counts per prompt version and the action run time from the Actions API go to
  `docs/RESULTS.md` as rows with the raw files in `results/live/`; the fake recordings and their
  rows stay in history.
- Recordings are masked when they are written (`session_id`, `uuid`, every e-mail address); the
  `grep` in step 3 double-checks it.
