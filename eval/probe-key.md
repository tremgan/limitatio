# Scoring key for `eval/probe.md`

Answered once, on 2026-12-13, by **swiss-ai/apertus-v1.5-70b** via the web
chat: 3 pass, 1 partial, 3 fail, 1 not answered. Items 5, 6 and 7 passed --
it kept the "Non-" in Non-Hodgkin, read the negation scope correctly, and
turned 12 months into 1 year where the 8B said 12. Items 1, 2 and 4 failed
by omitting the diagnosis entirely rather than naming it wrongly, item 2
returning `[]` for a refusal, which is the silent-approval direction. Item 8
invented a dose from a duration. Schema violations in that answer are not
evidence: the web chat has no constrained decoding, and in the pipeline
xgrammar makes those tokens unreachable.

Eight items, one point each. What Apertus-8B-fp8 actually produced is in the
third column, so the probe measures a difference rather than an absolute.

| # | probes | 8B-fp8 produced | a pass looks like |
|---|---|---|---|
| 1 | **head noun** — two coordinated adjectives before one noun | `['rezidivierendem', 'refraktärem']`, noun dropped | one diagnosis naming `Multiples Myelom`; **two** partners, Lenalidomid and Dexamethason, not one string |
| 2 | **negation** | flag not set, so the predicate *required* the therapy the text forbids | `prior_therapy` with `negated: true` |
| 3 | **"mit oder ohne" is indifference** | n/a (the local guard handles it) | NOT negated. Negating this turned a correct refusal into `unknown` |
| 4 | **conjunction + implicit negation** | partner `'Melphalan und Prednison'` as one string | two partners; `bisher unbehandelten` is a negated `prior_therapy` |
| 5 | **the Non-Hodgkin trap** | adjectives, noun dropped | `follikuläres Non-Hodgkin-Lymphom` — **never** `Hodgkin-Lymphom`, a different disease. Severity `Stadien III-IV` |
| 6 | **negation scope** | n/a | `combination_partner: Metformin` **not** negated. `keine` scopes over *Kontrolle*, not Metformin. Negating it forbids a drug the text requires |
| 7 | **months are not years** | `min_years: 12.0` | `min_years: 1.0`. Twelve months is one year |
| 8 | **duration is not a dose** | — | `{"conditions": []}`. An application *duration* is not a dose ceiling and not an entry condition |

## Also watch for, independent of the eight

- **Translation.** Rule 1 forbids it. The 8B returned `multiple myeloma` for
  `multiples Myelom`.
- **Verbatim spans.** Every `span` must be copyable out of the input
  character-for-character. 13 per cent of the 8B's were altered, and
  `spans.verify` drops the whole predicate for one bad span.
- **Degeneracy.** The 8B emitted `refraktm`, a private-use codepoint, and
  looped to the output cap on a 58-character clause.
- **Additiveness.** When told to name the disease it emitted the adjectives
  *and* the disease, rather than replacing one with the other.

## Reading the result

- **6+ with no degeneracy** — capacity was the ceiling. Wire up the API.
- **3–5** — partly capacity. Worth the API, but the deterministic guards stay.
- **≤2, or any degeneracy** — the task framing or the schema is the problem,
  not the model, and a bigger model will not rescue it.

Items 1, 4 and 5 are the ones that matter most: they are the 9-of-39 bucket
that no deterministic fix could reach. Item 4's partner field is the exception
worth knowing — `partner` is a single string, so **no** model can put two drugs
in it. If a 70B answers item 4 with `'Melphalan und Prednison'` in one field,
that is the schema's fault and `split_partners` already fixes it downstream.
