## Prompt regression

**FAIL** - 2 of 10 cases passed (model `claude-sonnet-5-5`)

Failing: `double-charge`, `invoice-copy`, `late-parcel`, `wrong-address`, `reset-link`, `locked-account`, `change-email`, `refund-status`

Recordings made by: claude-cli

| Case | Result | Detail |
|---|---|---|
| double-charge | fail | output is not valid JSON |
| invoice-copy | fail | output is not valid JSON |
| late-parcel | fail | output is not valid JSON; output is 485 characters, the limit is 300 |
| wrong-address | fail | output is not valid JSON; output does not match /"urgency":/s*"high"/; output is 330 ch... |
| reset-link | fail | output is not valid JSON |
| locked-account | fail | output is not valid JSON |
| change-email | fail | output is not valid JSON; output is 338 characters, the limit is 300 |
| refund-status | fail | output is not valid JSON; output is 588 characters, the limit is 300 |
| thanks | pass |  |
| size-question | pass |  |

### Compared with the base branch

| Case | Change | Before | Now |
|---|---|---|---|
| double-charge | regressed | pass | fail |
| invoice-copy | regressed | pass | fail |
| late-parcel | regressed | pass | fail |
| wrong-address | regressed | pass | fail |
| reset-link | regressed | pass | fail |
| locked-account | regressed | pass | fail |
| change-email | regressed | pass | fail |
| refund-status | regressed | pass | fail |
