# Results
Every number in README.md comes from a row below. Raw output of each run is in results/<run-id>/.

| ID | Metric | Value | Unit | Command | Date (UTC) | Environment | Commit | Raw |
|----|--------|-------|------|---------|------------|-------------|--------|-----|
| R1 | tests passed | 116 | tests | `pytest -p no:cacheprovider` | 2026-12-17 | E1 | a8e5e53 | results/20261217-tests/pytest.txt |
| R2 | pass rate of examples/ (good prompt, fake recordings) | 10/10 | cases | `prompt-regression check examples` | 2026-12-17 | E1 | a8e5e53 | results/20261217-demo/check-good.txt |
| R3 | pass rate of examples/bad-prompt/ (prompt without the JSON instruction, fake recordings) | 2/10 | cases | `prompt-regression check examples/bad-prompt` | 2026-12-17 | E1 | a8e5e53 | results/20261217-demo/check-bad-prompt.txt |
| R4 | exit code, examples/ (every case passes) | 0 | exit code | `prompt-regression check examples` | 2026-12-17 | E1 | a8e5e53 | results/20261217-demo/check-good.txt |
| R5 | exit code, examples/bad-prompt/ (cases broken by the prompt) | 1 | exit code | `prompt-regression check examples/bad-prompt` | 2026-12-17 | E1 | a8e5e53 | results/20261217-demo/check-bad-prompt.txt |
| R6 | exit code, bad prompt checked against the recordings of the good prompt (stale) | 1 | exit code | `prompt-regression check examples --prompt examples/bad-prompt/prompt.md --recordings examples/recordings` | 2026-12-17 | E1 | a8e5e53 | results/20261217-demo/check-stale.txt |

## Environments
E1: Linux x86_64, 6 vCPU, 11 GB RAM, Python 3.12.3, deps from the gate wheelhouse (pytest, pytest-socket, ruff); no LLM call, no network (fake provider only)

## Live-call budget
Cap for this repo: 30 calls. Used: 0 (run ids: none). Provider: `claude -p --model claude-sonnet-5-5 --output-format json`, subscription.
Calls that failed or were retried count toward the cap.
