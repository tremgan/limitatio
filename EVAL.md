# Eval

Compiler: `baseline` (rules only). Coverage is measured over condition-routed text.

| metric | value |
|---|---|
| snapshot | sl-2026-12.json.gz |
| blocks in | 4953 |
| records (trademark, code, text) | 2255 |
| distinct texts compiled | 1600 |
| rejected on an unverifiable span | 0 |
| blocks with >=1 condition | 1138 (50%) |
| mean span coverage | 9.7% |
| median span coverage | 7.1% |
| requires cost approval | 618 |
| payment segments routed out | 377 |
| cross-references captured | 27 |
| transmit codes found | 389 |

## Conditions extracted by kind

| kind | n |
|---|---|
| age | 740 |
| combination_partner | 714 |
| prescriber_specialty | 344 |
| line_of_therapy | 184 |
| prior_therapy | 18 |
| risk_profile | 7 |
| dose_ceiling | 3 |
