# proviso

Swiss health insurance pays for a drug only when it is used inside the fine
print attached to its listing, and stepping outside that fine print voids
coverage completely, even when the prescription is medically sound. This
compiles that fine print, prose attached to the preparations on the
Spezialitätenliste, into machine-checkable conditions, then evaluates a patient
case against them to report whether coverage holds, which exact clause fails,
and which facts the paperwork is still missing. The point is to tell a
physician, before they spend five hours writing a cost-coverage request under
Art. 71a-d KVV, whether they need to file one at all and what it has to contain.

## State

The rule-based compiler and the whole evaluation path work on the live corpus.
The LLM compiler is not written yet; it slots in behind `compile_block(block)
-> Limitatio`, the same signature `baseline.py` implements.

```
limitation blocks           4953
span violations                0
blocks with >=1 condition   2718 (55%)
mean span coverage           7.8%
```

Span coverage is the honest headline: the rules claim under a tenth of the
text, which is the gap a compiler has to close and the number it gets reported
against.

## Design

Two jobs, kept apart.

- **Compile** prose into a predicate. Offline, once per text hash, a model.
- **Evaluate** a predicate against a case. Request time, pure Python, no model.

Nothing decides at request time whether 300 mg exceeds a 300 mg ceiling, and
the deployed container holds no model credentials, because compiling never
happens there.

Verdicts are three-valued. `satisfied`, `violated`, or `unknown` when the case
is simply silent, and that third branch is the product: Art. 71d para 3 starts
the insurer's two-week clock only once a request is complete, so the list of
missing facts is what a physician can act on.

Two guards, because they fail differently.

- **Precision.** Every condition stores the verbatim span it came from, and a
  span that is not a literal substring of the source rejects the compile. This
  already earned its keep: it caught a greedy `<[^>]+>` in this repo's own tag
  stripping, which was silently deleting conditions in blocks containing raw
  thresholds like `<25 nmol/l`.
- **Recall.** Span coverage, the share of source characters claimed by some
  span, needs no labels. Low coverage means a dropped clause or legitimately
  non-conditional prose, so it ranks the blocks worth reading by hand.

Three things stay out of the predicate. Stopping rules such as "abandon at week
twelve if there is no response" are obligations after approval, not entry
conditions. The prior-cost-approval requirement is a procedural flag. The price
model paragraphs are mechanics between the company and the insurer, routed away
by rule before anything tries to read them as patient criteria.

## Data

The whole Spezialitätenliste comes from an open JSON API, no auth:

```
https://epl.bag.admin.ch/api/sl/public/medicinal-products?page=1&size=100
```

Pages are 1-indexed, `size` silently caps at 100, so the full list is 34 pages
and about 7 MB. The gzipped snapshot is committed on purpose: a new month is a
new dated file, so `git diff` shows exactly which Limitationes moved, and
`validFrom`/`validTo` let a case be evaluated against the text that applied on
the treatment date.

Conditions compose. A preparation carries a general block, coded `.XX`, whose
duties apply on top of whichever indication block matches, plus one block per
indication with its own code, dose and validity window. 1,162 blocks reference
another preparation's Limitatio, so the predicate table is a graph and not a
forest.

## Usage

```bash
uv venv && uv pip install -e ".[dev]"
uv run python -m proviso.pull --out data      # refresh the snapshot
uv run pytest -q
uv run python eval/run.py                     # scoreboard, writes EVAL.md
uv run uvicorn proviso.api:app --reload
```

```bash
curl -s localhost:8000/check -H 'content-type: application/json' -d @- <<'JSON'
{"trademark": "Cabometyx",
 "case": {"age_years": 61, "line_of_therapy": 2, "combination_partners": [],
          "planned_dose_mg": 60, "planned_dose_per": "day",
          "prior_therapies": [{"name": "Nivolumab", "outcome": "failed"}]}}
JSON
```

Both Cabometyx blocks come back `violated`: an approved drug for its approved
disease at a correct dose, with no entitlement, because the second-line block
wants prior VEGF-targeted therapy and first-line practice has moved to
immunotherapy combinations. That is the case the tool exists for.

`POST /qualifying` inverts the query: given a case, which preparations'
Limitationes does it satisfy. That is the Art. 71a test that no alternative is
available on the SL, and it is a linear scan with no model in it.

## What this does not do

It does not assess therapeutic benefit, assign an OLUtool benefit category, or
predict a decision. Those are the Vertrauensarzt's under Art. 38b KLV, and
staying clear of them is deliberate. OLUtool scores the evidence once you are
inside the exception; this says whether you are inside it.

## Not here yet

- The LLM compiler behind `compile_block`.
- `eval/gold.jsonl`, hand-annotated predicates, and more cases in `eval/cases/`
  written from the prose rather than synthesised from a predicate.
- Concept linking, mapping free text like "zielgerichtete Therapie gegen VEGF"
  onto ATC codes from the `/filters` endpoint. This is the weakest part of the
  design: a wrong mapping yields a confidently wrong verdict with a perfectly
  valid span attached.
- No database. 4,953 blocks fit in memory and the inverted query is a linear
  scan. Revisit if the predicate table outgrows a process.
