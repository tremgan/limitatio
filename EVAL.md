# Eval

Compiler: `baseline` (rules only). Coverage is measured over condition-routed text.

| metric | value |
|---|---|
| snapshot | sl-2026-12.json.gz |
| blocks in | 4953 |
| distinct blocks | 1917 |
| compiled | 1917 |
| rejected on an unverifiable span | 0 |
| blocks with >=1 condition | 1052 (55%) |
| mean span coverage | 10.3% |
| median span coverage | 7.7% |
| requires cost approval | 604 |
| payment segments routed out | 369 |
| cross-references captured | 27 |
| transmit codes found | 386 |

## Conditions extracted by kind

| kind | n |
|---|---|
| combination_partner | 678 |
| age | 671 |
| prescriber_specialty | 333 |
| line_of_therapy | 176 |
| prior_therapy | 18 |
| risk_profile | 7 |
| dose_ceiling | 3 |
