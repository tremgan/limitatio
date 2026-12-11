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

## The parts

Data flows in one direction, and every boundary exists because the two sides
fail differently or run at different times.

```
SL JSON API
   │  pull.py          fetch, flatten to one record per limitation block
   ▼
data/sl-YYYY-MM.json.gz
   │  segment.py       strip markup, split into segments, route by rule
   ▼
segments tagged condition | obligation | payment | cost_approval | transmit | cross_ref
   │  baseline.py      (or, later, the LLM compiler) conditions only
   ▼
Limitatio  ──► spans.py   verify every span, measure coverage
   │
   │  + Case
   ▼
evaluate.py            satisfied | violated | unknown, with the spans for each
   │
   ▼
api.py                 /check, /qualifying
```

| module | what it does |
|---|---|
| `pull.py` | Pulls the Spezialitätenliste from the ePL API, writes a dated gzipped snapshot, and flattens the nested response to one record per limitation block with its product context. Also exposes `latest()` and `fetch_filters()`, the latter being the whole ATC tree in one call. |
| `segment.py` | The deterministic half of parsing. Strips real HTML tags only, splits on the markup, and routes each segment to one of six buckets by regex. No model runs before this point, and it is why the model later sees sentences instead of documents. |
| `schema.py` | The nine leaf condition types the live texts actually use, the boolean `all_of` and `any_of` nodes, the three non-predicate buckets, and the `Case`. This file is the contract between the compiler and the evaluator, so changing it is the only way to change what either can express. |
| `baseline.py` | The rules compiler. High precision, deliberately low recall, and it exists both to make the pipeline run without an API key and to be the number a model compiler is reported against. Implements `compile_block(block) -> Limitatio`, which is the seam the LLM compiler drops into. |
| `spans.py` | The two guards. `verify()` rejects any condition whose span is not a verbatim substring of the source, which catches invention. `coverage()` reports the share of source characters claimed by some span, which catches omission, and neither needs a label. |
| `evaluate.py` | Kleene three-valued evaluation of a predicate against a case, plus `report()`, which returns the verdict together with the violated spans and the missing ones. Pure Python by design, so no model and no credentials are involved at request time. |
| `synth.py` | Builds satisfying, ablated and contradicted cases from a predicate, for the property test. It can only exercise the evaluator, since cases derived from a predicate are consistent with a misparse. |
| `api.py` | `POST /check` evaluates a case against one preparation's blocks and merges the general `.XX` block's duties into each answer. `POST /qualifying` inverts the question and scans every compiled predicate for the ones a case satisfies, which is the Art. 71a no-alternative test. `GET /healthz` reports corpus size. |

| elsewhere | what it does |
|---|---|
| `eval/run.py` | Prints the scoreboard and writes `EVAL.md`. Exits non-zero on any span violation or if the condition yield falls below 40 per cent, which is what makes it a usable CI gate. |
| `eval/cases/` | Cases written by reading the prose. These are the only ones that test the compiler rather than the evaluator. |
| `tests/` | Kleene truth tables, the span guards, the property test over every predicate the baseline compiles off the real snapshot, and the end to end walkthrough. |
| `.github/workflows/ci.yml` | ruff, pytest, then the eval gate, with the scoreboard written into the run summary. |
| `.github/workflows/refresh.yml` | Monthly cron. Pulls the current SL, recompiles, and opens a pull request if anything moved, so the diff is the list of Limitationes that changed. |
| `Dockerfile` | One image on the uv base, uvicorn, the snapshot baked in at `/app/data`. Nothing in it needs a secret, because nothing in it compiles. |

Three boundaries are worth defending if anyone asks. Segmentation is separate
from extraction because markup is free and reliable while a model is neither.
Compiling is separate from evaluating because one is an offline cost per
changed text and the other is a per request guarantee that has to be
reproducible. And the span is carried on every condition rather than discarded
after parsing, because it is simultaneously the hallucination guard, the recall
measure and the citation a physician needs in order to trust the answer.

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

Install it, or work on it:

```bash
uv pip install .                              # or: pip install .
proviso-pull                                  # writes $PROVISO_DATA, default ./data
```

```bash
uv venv && uv pip install -e ".[dev]"
uv run pytest -q
uv run python eval/run.py                     # scoreboard, writes EVAL.md
uv run uvicorn proviso.api:app --reload
```

Snapshots are found through `PROVISO_DATA`, defaulting to `data/` under the
working directory, so an installed wheel behaves the same as a checkout.

```bash
docker build -t proviso . && docker run -p 8000:8000 proviso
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
