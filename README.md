# limitatio

> In Switzerland, a **limitatio** (marked with an **L** in the Federal Office of
> Public Health's Spezialitätenliste) is a condition or restriction on when
> basic health insurance (OKP) covers a prescription medication.

Swiss health insurance pays for a drug only when it is used inside the fine
print attached to its listing, and stepping outside that fine print voids
coverage completely, even when the prescription is medically sound. This
compiles that fine print, prose attached to the preparations on the
Spezialitätenliste, into machine-checkable conditions, then evaluates a patient
case against them to report whether coverage holds, which exact clause fails,
and which facts the paperwork is still missing. The point is to tell a
physician, before they spend five hours writing a cost-coverage request under
Art. 71a-d KVV, whether they need to file one at all and what it has to
contain.[^legal]

## Results

Scored against 50 blocks and 144 conditions in `eval/gold.json`, **written by a
model and not yet reviewed by a person.** A review pass puts the labels
themselves about 124 conditions short, with exclusions the least well covered,
so recall currently measures the labels as much as the compiler.
`limitatio-annotate` builds the Label Studio project for the human pass.

`det` counts a condition when the kind matches and the spans overlap — was the
clause noticed. `exact` adds `fields_agree`: the decoded values and the polarity
too. `safe` is the share of blocks where *every* annotated condition was found,
over the 47 blocks that carry one.

```
                          det F1              exact F1          safe
rules                    40.6 [30.6, 49.5]   40.6 [30.6, 49.5]    0%
Apertus-8B  per clause    45.9 [38.5, 53.8]   33.2 [25.9, 40.8]   26%
Apertus-70B + diagnosis   61.4 [54.1, 70.0]   52.3 [43.5, 61.9]   49%
  unioned with the rules  63.2 [55.3, 72.2]   55.7 [45.7, 66.5]   47%
  through Pydantic AI     58.5 [52.5, 65.7]   49.2 [42.0, 57.4]   55%
```

Intervals are a cluster bootstrap over blocks. Two compilers are compared with a
paired bootstrap on the difference rather than by eyeballing two overlapping
intervals (`limitatio-score X --against Y`).

Three findings the paired comparisons support:

**Taking an obligation off a call beats adding an instruction.** Asking for the
disease in its own call, and removing `Diagnosis` from the per-clause grammar
entirely, moved detection F1 +12.6 [+4.7, +21.6] and recall +11.4 [+1.3, +22.4].
Every interval excludes zero.

**Model size bought precision, not recall.** 70B against 8B on the same blocks
and prompt: precision +7.9 [+2.2, +13.8], recall −0.2 [−12.6, +11.6].

**Unit size is what recall rests on.** Two configurations kept as controls: the
whole block instead of clauses costs 19.4 recall points and decays with length;
routing without splitting costs 16.0. The router adds a further 3.5 recall and
8.4 precision once the units are already small.

The rules and the model err in opposite directions — the rules high precision
and low recall, the model the reverse — which is why the union leads on both F1
columns.

### What would make it useful

The two errors are not worth the same. A **missed** condition becomes a
confident wrong "covered", the failure that could cost a patient their coverage.
An **extra** condition becomes another `unknown`, which surfaces as one more
fact the request has to document. So recall is the safety metric and precision
the patience metric, and they get different bars.

The unit that matters is the block, not the condition: a predicate is safe only
if every condition in its block was caught. At 2.88 annotated conditions per
block, per-condition recall compounds.

| blocks fully caught | per-condition recall needed |
|---|---|
| 50% | 78.6% |
| 80% | 92.5% |
| 90% | 96.4% |
| 99% | 99.7% |

| | recall | precision | what it can say |
|---|---|---|---|
| **Drafting aid** (the goal) | **≥ 90%** | **≥ 70%** | Surfaces the clauses and the missing facts; never asserts coverage. ~75% of blocks complete, so a reviewer verifies a list instead of re-reading the prose. |
| **Authority** (not the goal) | ≥ 99.7% | high | States coverage itself. Out of reach, and where a drafting aid would become a medical device. |
| **Today** (highest recall) | 79.2% [72.4, 85.6] | 46.3% [40.0, 55.0] | 55% of blocks complete. Against unreviewed annotations. |

Recall is the binding constraint: about 11 points short, against 24 for
precision, but a missed condition is the error that costs coverage and an extra
one costs a line of paperwork.

## The vocabulary

Ten condition kinds, and they are the whole contract — a compiler may say
nothing else, because anything else fails validation and is dropped. Under local
vLLM the schema also constrained the logits; the hosted endpoint accepts
`response_format` and ignores it, so there the schema filters after the answer
rather than constraining during it, and a quarter of what the model writes is
dropped that way. Pydantic AI with a *named* tool call takes adherence from
74.5% to 100%.

One real block, each compiled condition tinted in the colour of its kind. The
five kinds this block does not use are greyed out.

![A Spezialitätenliste limitation block with every compiled condition highlighted in the colour of its kind, and a legend giving each kind's meaning and decoded value](docs/condition-vocabulary.svg)

**Every condition carries the characters it came from.** The tint marks the
`span`, stored on the condition and checked against the source: a span that is
not a literal substring rejects the whole compile. It is the hallucination
guard, the label-free recall measure and the citation a physician checks.

**Two stacked rules are two conditions reading the same words differently.**
"mindestens zwei Therapien" is a `line_of_therapy` — at least two treatments
before this, so third line — and the opening of a `prior_therapy` naming which
drugs and demanding they failed. Neither reading contains the other.

**A kind is not a tag, it is a decode.** `erwachsenen Patienten` becomes
`min_years 18`; `395 mg alle 3 Wochen` becomes a rate the evaluator compares a
planned dose against. Where a kind's values are closed — `severity` against the
published scales, `prescriber_specialty` against the specialty list — the
vocabulary is enforced, because a kind with an open value space becomes the one
a model reaches for when it wants to say something the schema has no room for.
Removing `diagnosis` from the clause pass sent the disease straight into
`severity` while that was free text: 17 came back carrying `multiplem Myelom` or
`HR-positiv`, none a grade.

The figure is generated: `uv run python docs/vocabulary_figure.py` rebuilds it
from `eval/gold.json`, so it cannot drift from the schema.

Apertus is the model because of what these texts are: Swiss administrative
German and French in the register of federal ordinance prose. Its corpus is
openly documented and includes the Swiss legal and administrative web these
documents come from, and the weights, the data and the licence are all nameable
— which is the difference between a compiled predicate you can defend to a
regulator and one you cannot.

## Design

Two jobs, kept apart.

- **Compile** prose into a predicate. Offline, once per text hash, a model.
- **Evaluate** a predicate against a case. Request time, pure Python, no model.

Nothing decides at request time whether 300 mg exceeds a 300 mg ceiling, and the
deployed container holds no model credentials, because compiling never happens
there.

Verdicts are three-valued: `satisfied`, `violated`, or `unknown` when the case
is silent. That third branch is the product — Art. 71d para 3 starts the
insurer's two-week clock only once a request is complete, so the list of missing
facts is what a physician can act on.

Two guards, because they fail differently.

- **Precision.** Every condition stores its verbatim span, and a span that is not
  a literal substring of the source rejects the compile. This caught a greedy
  `<[^>]+>` in this repo's own tag stripping, which was deleting conditions in
  blocks containing thresholds like `<25 nmol/l`.
- **Recall.** Span coverage, the share of source characters claimed by some span,
  needs no labels. Low coverage means a dropped clause or legitimately
  non-conditional prose, so it ranks the blocks worth reading by hand.

Negation is a flag on the condition rather than a `Not` node. Seven of fifty
sampled blocks negate a clause — "Keine vorherige systemische Behandlung" — and
every one negates a single clause rather than a group, so a flag keeps the
schema non-recursive.

Three things stay out of the predicate: stopping rules ("abandon at week twelve
if there is no response") are obligations after approval, the
prior-cost-approval requirement is a procedural flag, and price-model paragraphs
are mechanics between company and insurer, routed away by rule before anything
reads them as patient criteria.

## Layout

Three distributions in a uv workspace. The dependency graph is a line: both
halves depend on the core and neither depends on the other, which is why the
compile side carries no fastapi and the serving image no torch.
`tests/test_boundary.py` asserts it in both directions.

```
core/     limitatio-core      the predicate schema and artifact paths. pydantic, nothing else
compile/  limitatio-compile   pulls the SL, compiles prose to predicates, writes the artifact
serve/    limitatio           reads the artifact, evaluates a case, serves the API
```

```
SL JSON API
   │  pull.py       fetch, flatten to one record per limitation block
   ▼  segment.py    strip markup, split into segments, route by rule
segments tagged condition | obligation | payment | cost_approval | transmit | cross_ref
   │  compiler/     baseline rules or Apertus, conditions only
   │  spans.py      verify every span, measure coverage
   │  build.py      reject an unverifiable compile, write the artifact
   ▼  lake.py       MERGE into Delta, prune delistings, export
Delta table (local, or ADLS Gen2)   ◄── system of record, time travel
   ▼
predicates-YYYY-MM.json.gz   ◄── the boundary. nothing crosses it but JSON
   │  store.py      load and index by trademark
   ▼  evaluate.py   + Case → satisfied | violated | unknown, with spans
api.py              /check, /qualifying, /healthz
```

Two model backends behind one `compile_block(block) -> Limitatio` seam:
`compiler/remote.py` (hosted endpoint through the official OpenAI client) and
`compiler/agent.py` (Pydantic AI, which forces the named tool call this endpoint
needs). A run is named rather than configured — `experiments.toml` holds one
table per run and the predictions file records which table produced it.

`compiler/audit.py` writes one record per model call: the input, the untouched
answer, what validated, every guard stage replayed, the final predicate and the
annotation. The parse and the guards are pure, so it rebuilds from stored
answers with no model, which is what separates a model error from a
post-processing one.

**No data lives in this repository.** `data/` is ignored; the one tracked sample
is `tests/fixtures/sl-sample.json.gz`, 34 KB, so CI never calls the federal API.
Two snapshots predate the move to the lake and remain in git history — they came
from the open federal API, so nothing in them is confidential.

Why a lakehouse for 2,255 rows, which is not scale: the questions that matter
are what changed between two publications and which text was in force on a given
treatment date. That is slowly-changing-dimension data with an audit
requirement, which is what MERGE and time travel are for. Written through
delta-rs, so no Spark, no JVM, no cluster. The serving tier never queries the
table — it reads the export, because a request-time query trades a guarantee for
a network call, and the machine holding patient data should not hold storage
credentials.

## Data

The whole Spezialitätenliste comes from an open JSON API, no auth:

```
https://epl.bag.admin.ch/api/sl/public/medicinal-products?page=1&size=100
```

Pages are 1-indexed and `size` silently caps at 100, so the full list is 34
pages and about 7 MB.

```
limitation blocks as served              4953
records (trademark, code, text)          2255
distinct texts compiled                  1600
rejected on an unverifiable span            0
records with >=1 condition               1138 (50%)
mean span coverage                        9.7%
```

The rules claim about a tenth of the condition text, which is the gap a compiler
closes and the number it is reported against. It is measured over
condition-routed segments, since price-model and cross-reference prose is text
no condition should claim.

Conditions compose. A preparation carries a general block, coded `.XX`, whose
duties apply on top of whichever indication block matches, plus one block per
indication with its own code, dose and validity window. 1,162 blocks reference
another preparation's Limitatio, so the predicate table is a graph, not a
forest.

## Usage

```bash
uv sync                                     # all three workspace members
uv run limitatio-pull                       # SL -> data/sl-YYYY-MM.json.gz
uv run limitatio-build                      # -> Delta table + export
uv run pytest -q
uv run limitatio-eval                       # scoreboard, writes EVAL.md
uv run uvicorn limitatio.api:app --reload
```

Snapshots and artifacts are found through `LIMITATIO_DATA`, defaulting to
`data/`, so an installed wheel behaves like a checkout.

```bash
LIMITATIO_RUN=dx uv run limitatio-predict --compiler llm   # 70B, diagnosis per block
uv run limitatio-score eval/preds-dx.json --against eval/preds-baseline.json
uv run limitatio-audit eval/preds-dx.json                  # input, answer, each guard stage
uv run limitatio-annotate --preds eval/preds-dx.json       # Label Studio project
```

A run table that sets `base_url` goes to a hosted endpoint instead of loading
weights, which needs neither a GPU nor the `model` extra. Serving is the only
thing that ships as an image; compiling runs from the wheel.

```bash
docker build -t limitatio-serve . && docker run -p 8000:8000 limitatio-serve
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

`POST /qualifying` inverts the query — given a case, which preparations'
Limitationes does it satisfy. That is the Art. 71a test that no alternative is
available on the SL, and it is a linear scan with no model in it.

## What this does not do

It does not assess therapeutic benefit, assign an OLUtool benefit category, or
predict a decision. Those are the Vertrauensarzt's under Art. 38b KLV, and
staying clear of them is deliberate. OLUtool scores the evidence once you are
inside the exception; this says whether you are inside it.

## Not here yet

- **A gold set a person has reviewed**, which every number above waits on. The
  review so far was model-driven, so it produces a list for a clinician to
  adjudicate rather than a replacement. `eval/gold.json` and `eval/cases/` are
  marked `reviewed: false`.
- **Closed value spaces for `prior_therapy` and `line_of_therapy`**, at 20.7 and
  31.6 per cent precision. Both have a nameable vocabulary to close against, the
  way `severity` and `prescriber_specialty` already are.
- **Concept linking**, mapping free text like "zielgerichtete Therapie gegen
  VEGF" onto ATC codes. Deferred because a mapping error yields a confident
  verdict with a valid span attached, which the span guard cannot catch, so it
  needs its own check first.
- **No database.** 2,255 records over 1,600 distinct texts fit in memory and the
  inverted query is a linear scan. Revisit if the predicate table outgrows a
  process.

[^legal]: Art. 52 KVG (SR 832.10) makes the obligation to pay reach only drugs
    on the SL and used within their Limitierung. Art. 73 KVV (SR 832.102) lets
    the BAG attach one, confined to quantity or medical indications. The
    practice, including the **L** marking, is in the BAG's [Handbuch betreffend
    die Spezialitätenliste](https://www.bag.admin.ch/dam/de/sd-web/eWqYyGMBwYb0/handbuch-betreffend-die-spezialitaetenliste-gueltig-ab-1-1-2025.pdf).
    Art. 71a-d KVV govern cost-coverage requests outside a Limitierung; Art. 38b
    KLV assigns the benefit assessment to the Vertrauensarzt, which this
    deliberately does not touch.
