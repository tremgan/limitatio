# Eval

Compiler: `baseline` (rules only). Coverage is measured over condition-routed text.

| metric | value |
|---|---|
| snapshot | sl-sample.json.gz |
| blocks in | 168 |
| records (trademark, code, text) | 52 |
| distinct texts compiled | 50 |
| rejected on an unverifiable span | 0 |
| blocks with >=1 condition | 33 (63%) |
| mean span coverage | 13.6% |
| median span coverage | 10.9% |
| requires cost approval | 22 |
| payment segments routed out | 17 |
| cross-references captured | 2 |
| transmit codes found | 9 |

## Conditions extracted by kind

| kind | n |
|---|---|
| combination_partner | 29 |
| age | 20 |
| line_of_therapy | 5 |
| prescriber_specialty | 5 |
| dose_ceiling | 2 |
| prior_therapy | 1 |
| risk_profile | 1 |
