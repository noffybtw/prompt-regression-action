# Results
Every number in README.md comes from a row below. Raw output of each run is in results/<run-id>/.

| ID | Metric | Value | Unit | Command | Date (UTC) | Environment | Commit | Raw |
|----|--------|-------|------|---------|------------|-------------|--------|-----|
| R1 | tests passed | 155 | tests | `pytest -p no:cacheprovider` | 2026-12-17 | E1 | 205a9a7 | results/20261217-tests/pytest.txt |
| R2 | pass rate of examples/ (good prompt, claude-cli recordings, late-parcel allows normal or high) | 10/10 | cases | `prompt-regression check examples` | 2026-12-17 | E1 | 205a9a7 | results/20261217-demo/check-good.txt |
| R3 | pass rate of examples/bad-prompt/ (prompt without the JSON instruction, claude-cli recordings) | 2/10 | cases | `prompt-regression check examples/bad-prompt` | 2026-12-17 | E1 | 205a9a7 | results/20261217-demo/check-bad-prompt.txt |
| R4 | exit code, examples/ (every case passes) | 0 | exit code | `prompt-regression check examples` | 2026-12-17 | E1 | 205a9a7 | results/20261217-demo/check-good.txt |
| R5 | exit code, examples/bad-prompt/ (cases broken by the prompt) | 1 | exit code | `prompt-regression check examples/bad-prompt` | 2026-12-17 | E1 | 205a9a7 | results/20261217-demo/check-bad-prompt.txt |
| R6 | exit code, bad prompt checked against the recordings of the good prompt (stale) | 1 | exit code | `prompt-regression check examples --prompt examples/bad-prompt/prompt.md --recordings examples/recordings` | 2026-12-17 | E1 | 205a9a7 | results/20261217-demo/check-stale.txt |
| R7 | live preflight, one counted call | ok | result | `prompt-regression preflight --provider claude-cli --calls results/live/calls.jsonl --budget 30` | 2026-12-17 | E2 | 5b14418 | results/live/run-log.txt |
| R8 | live pass rate of examples/, first check (late-parcel allowed urgency normal only) | 9/10 | cases | `prompt-regression check examples --write-results results/live/good-results.json --summary-file results/live/good-summary.md` | 2026-12-17 | E2 | 5b14418 | results/live/first-check/good-summary.md |
| R9 | live pass rate of examples/, re-check after late-parcel allows normal or high (no new call) | 10/10 | cases | `prompt-regression check examples --write-results results/live/good-results.json --summary-file results/live/good-summary.md` | 2026-12-17 | E2 | 205a9a7 | results/live/good-summary.md |
| R10 | live pass rate of examples/bad-prompt/, baseline = the re-check | 2/10 | cases | `prompt-regression check examples/bad-prompt --baseline results/live/good-results.json --summary-file results/live/bad-summary.md` | 2026-12-17 | E2 | 205a9a7 | results/live/bad-summary.md |
| R11 | live calls used (one preflight, twenty calls, no retry; cap 30) | 21 | calls | `prompt-regression preflight` and the two `prompt-regression record ... --provider claude-cli` commands of docs/LIVE.md | 2026-12-17 | E2 | 5b14418 | results/live/calls.jsonl |

## Environments
E1: Linux x86_64, 6 vCPU, 11 GB RAM, Python 3.12.3, deps from the gate wheelhouse (pytest, pytest-socket, ruff); no LLM call, no network (`check` reads the committed recordings, the live ones of E2)

E2: live recording, same host class as E1 (Linux x86_64, 6 vCPU, 11 GB RAM, Python 3.12.3), Claude Code CLI 2.1.318, model claude-sonnet-5-5, subscription, network on; recording run on commit 5b14418 (R7, R8, R11), re-check on 205a9a7 from the same recordings without a call (R9, R10)

## Live-call budget
Cap for this repo: 30 calls. Used: 21 of 30 (run id: live, 2026-12-17: one preflight, ten calls for examples/, ten for examples/bad-prompt/; 0 retries). Provider: `claude -p --model claude-sonnet-5-5 --output-format json`, subscription.
Calls that failed or were retried count toward the cap.
Cost: no row. Each recording keeps the CLI envelope with `total_cost_usd`: an API-equivalent figure reported by the CLI; not money paid under the subscription.
