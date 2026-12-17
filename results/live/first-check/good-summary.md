## Prompt regression

**FAIL** - 9 of 10 cases passed (model `claude-sonnet-5-5`)

Failing: `late-parcel`

Recordings made by: claude-cli

| Case | Result | Detail |
|---|---|---|
| double-charge | pass |  |
| invoice-copy | pass |  |
| late-parcel | fail | json_schema: $.urgency: not one of the allowed values |
| wrong-address | pass |  |
| reset-link | pass |  |
| locked-account | pass |  |
| change-email | pass |  |
| refund-status | pass |  |
| thanks | pass |  |
| size-question | pass |  |
