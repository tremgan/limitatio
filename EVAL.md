# Eval

Compiler: `rules` (no model). Coverage is measured over the whole block.

| metric | value |
|---|---|
| snapshot | sl-2026-12.json.gz |
| blocks in | 4953 |
| records (trademark, code, text) | 2255 |
| distinct texts compiled | 1598 |
| rejected on an unverifiable span | 0 |
| predicates no patient can satisfy | 3 |
| conditions dropped by a vocabulary | 11 |
| blocks with >=1 condition | 1173 (52%) |
| mean span coverage | 7.0% |
| median span coverage | 5.1% |
| requires cost approval | 618 |
| payment segments routed out | 377 |
| cross-references captured | 27 |
| transmit codes found | 389 |

## Conditions extracted by kind

| kind | n |
|---|---|
| age | 698 |
| combination_partner | 562 |
| prescriber_specialty | 303 |
| prior_therapy | 188 |
| risk_profile | 6 |
| dose_ceiling | 3 |
