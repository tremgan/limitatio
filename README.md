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

**Live:** <https://www.limitatio.ch/demo>

The site currently serves a preview: 67 of the 1,288 preparations that carry a
Limitatio, out of 3,372 on the Spezialitätenliste. A preparation outside that
set answers 404 because it is not loaded. Of its 76 blocks, 46 come from the
70B run and 30 from the rules — `replay` gives a block to the model only where
its spans verify and the rules answer the rest, so the preview is mixed by
construction and `/healthz` reports the split.

## The vocabulary

Ten condition kinds. A compiler may emit nothing else, and `core/schema.md`
says why the ten are these ten and what the contract deliberately will not say.
One real block below, each compiled condition tinted in the colour of its kind,
with the kinds this block does not use greyed out. The figure predates
`monotherapy`, which has no field to show.

![A Spezialitätenliste limitation block with every compiled condition highlighted in the colour of its kind, and a legend giving each kind's meaning and decoded value](docs/condition-vocabulary.svg)

**Every condition carries the characters it came from.** The tint marks the
`span`, stored on the condition and checked against the source: a span that is
not a literal substring rejects the whole compile. It is the hallucination
guard, the label-free recall measure and the citation a physician checks.

**`line_of_therapy` was merged into `prior_therapy`.** Only 5 of 14 annotated
line spans name a line; the other 9 count previous treatments, and 14 of the 15
cross-kind disagreements in the corpus were one of those nine. A line is a count
plus one, so one kind carries the drugs and the bound together.

**A kind is not a tag, it is a decode.** `erwachsenen Patienten` becomes
`min_years 18`; `395 mg alle 3 Wochen` becomes a rate the evaluator compares a
planned dose against. Where a kind's values are closed — `severity` against the
published scales, `prescriber_specialty` against the specialty list — the
vocabulary is enforced, because a kind with an open value space becomes the one
a model reaches for when it wants to say something the schema has no room for.
Removing `diagnosis` from the clause pass sent the disease straight into
`severity` while that was free text: 17 came back carrying `multiplem Myelom` or
`HR-positiv`, none a grade.

Apertus is the model because of what these texts are: Swiss administrative
German and French in the register of federal ordinance prose. Its corpus is
openly documented and includes the Swiss legal and administrative web these
documents come from, and the weights, the data and the licence are all nameable
— which is the difference between a compiled predicate you can defend to a
regulator and one you cannot.

## Results

Scored against 50 blocks and 149 conditions in `eval/gold.json`, **written by a
model and not yet reviewed by a person.** An earlier review pass puts the labels
themselves about a hundred conditions short, with exclusions the least well
covered, so recall measures the labels as much as the compiler.

Fifty blocks is a budget rather than a sample design. A full pass over them costs
about $0.28 at the hosted endpoint, so the corpus of 2,255 is affordable to
*compile* once and unaffordable to *evaluate* repeatedly. That is also why the
intervals are wide: a four-point difference on 50 blocks is noise, which is what
the paired bootstrap exists to decide.

`det` counts a condition when the kind matches and the spans overlap — was the
clause noticed at all. `exact` adds `fields_agree`: the decoded values and the
polarity too. `safe` is the share of the 47 condition-bearing blocks where
*every* annotated condition was found. `silent` counts cases reported
`satisfied` that the prose refuses, over 25 hand-written cases.

```
                      detection            exact                safe   silent
                      precision  recall    precision  recall
rules (regex)           88.4      25.5       88.4      25.5      0%      6
Apertus 8B              40.9      45.0       34.8      38.3     28%      3
Apertus 70B             57.1      70.5       47.8      59.1     45%      2
```

Precision and recall rather than one F1 per column, because the two are not
worth the same here and an average hides the one that matters. The rules row is
the clearest case: 88.4 precision reads well until the recall beside it says the
compiler read a quarter of what is there, and `safe` says it caught every
condition in none of the 47 blocks.

All three were scored on 18 December 2026 against the same gold set, through
`limitatio-score`. **A schema change invalidates every predictions file written
before it**, which is not a formality: two field tightenings stopped 26 of 33
runs in `eval/` from loading, and the figures this table carried before them
could not be reproduced. Nothing measured before 18 December appears here, since
the gold set, the prompt, the extraction unit and the schema all moved that day.

One case cannot be scored and is named in the output rather than skipped:
`cabometyx_post_io` points at a block outside the gold set, so no run compiles
it. A skipped case reads exactly like an agreeing one.

**The 70B beats the 8B on every figure, with every interval excluding zero.**
Paired over the same blocks, `limitatio-score X --against Y`:

```
  detection  precision +16.2 [+9.3, +23.3]   recall +25.5 [+15.4, +35.5]   f1 +20.3 [+13.0, +27.5]
  exact      precision +13.1 [+5.7, +20.3]   recall +20.8 [+12.1, +29.3]   f1 +16.4 [+9.3, +23.2]
```

That reverses what this project recorded twice. Measured at clause level the
same comparison moved precision +7.9 [+2.2, +13.8] and recall −0.2
[−12.6, +11.6], and the conclusion drawn was that model size bought precision
and no recall at all. Over whole blocks it buys 25 points of recall. The
plausible mechanism is the unit: a clause is short enough that an 8B loses
little, and a nine-thousand-character block is not.

The same change retires an earlier control rather than confirming it. Whole
blocks against clauses cost 19.4 recall points when it was measured, on the 8B,
with the cue router in place. Four things differ now — the model, the unit, the
prompt and the gold set — so that number is no longer a claim about anything
testable, and the only defensible statement is that the configuration in the
table is the best measured so far.

**Taking an obligation off a call still beats adding an instruction.** Asking
for the disease in its own call, with `Diagnosis` removed from the extraction
grammar, moved detection f1 +12.6 [+4.7, +21.6] and recall +11.4 [+1.3, +22.4]
when it was introduced. It remains the only prompt-side change here that paid.

### What would make it useful

The two errors are not worth the same. A **missed** condition becomes a
confident wrong "covered", the failure that could cost a patient their coverage.
An **extra** condition becomes another `unknown`, which surfaces as one more
fact the request has to document. So recall is the safety metric and precision
the patience metric, and they get different bars.

The unit that matters is the block: a predicate is safe only if every condition
in its block was caught. At 3.17 annotated conditions per condition-bearing
block, per-condition recall compounds.

| blocks fully caught | per-condition recall needed |
|---|---|
| 50% | 80.4% |
| 80% | 93.2% |
| 90% | 96.7% |
| 99% | 99.7% |

Over the 47 blocks that carry a condition, the same denominator `safe` uses.
The model assumes misses are independent, which they are not — at 70.5% recall
it predicts 33% of blocks complete and the measured figure is 45% — so read it
as the shape of the problem rather than as a forecast.

| | recall | precision | what it can say |
|---|---|---|---|
| **Drafting aid** (the goal) | **≥ 90%** | **≥ 70%** | Surfaces the clauses and the missing facts, and never asserts coverage. About 72% of blocks complete, so a reviewer verifies a list instead of re-reading the prose. |
| **Authority** (not the goal) | ≥ 99.7% | high | States coverage itself. Out of reach, and the point where a drafting aid would become a medical device. |
| **Today** | 70.5% [61.9, 78.9] | 57.1% [49.2, 65.1] | 45% of blocks complete, and 2 of 25 cases approved where the prose refuses. Against unreviewed annotations. |

Today is the 70B over whole blocks, with the disease asked for separately, which
is also what the deployed artifact is compiled by. Recall is about 20 points
short of the bar and precision about 13. Recall is the one to buy: a missed
condition is the error that costs coverage, and an extra one costs a line of
paperwork. The two silent approvals come before either, and one of them is a
disjunction the schema flattens into a conjunction — `core/schema.md` records
which gaps are being closed and which are declined.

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

## Layout

Three distributions in a uv workspace. The dependency graph is a line: both
halves depend on the core and neither depends on the other, which is why the
compile side carries no fastapi and the serving image no torch.
`tests/test_boundary.py` asserts it in both directions.

```
core/     limitatio-core      the schema, the evaluator, the vocabularies. pydantic + dotenv
compile/  limitatio-compile   pulls the SL, compiles prose to predicates, writes the export
db/       schema.sql, load.py the Postgres schema and the loader that fills it
backend/  limitatio           queries Postgres, evaluates a case, answers JSON
frontend/ the page             a client of that API, built to static files
```

Two deployable units and two images. The API holds the database credential and
answers `/check`, `/qualifying`, `/preparations` and `/healthz`; the page holds
nothing and asks the API for everything it knows. `compose.yml` runs the three
of them, database included.

```
                     ┌──────────────────────────────────────────────┐
  BAG Spezialitäten- │ compile/  a wheel. offline, once per text     │
  liste JSON API ───▶│           hash, wherever the API key is       │
                     │                                              │
                     │   pull.py     one record per limitation block │
                     │   segment.py  markup out, text and breaks in  │
                     │   route.py    which half a segment is: payment │
                     │               | cost_approval | transmit |    │
                     │               cross_ref | obligation |        │
                     │               condition. German cues, so the  │
                     │               model is not filtered by them.  │
                     │               Builds the record around the    │
                     │               predicate out of those halves   │
                     │   compiler/   the rules, or Apertus through   │
                     │               remote.py or agent.py           │
                     │   spans.py    verify every span, measure      │
                     │   main.py     drop an unverifiable compile    │
                     └───────────────────────┬──────────────────────┘
                                             │ predicates-YYYY-MM.json.gz
                                             ▼ db/load.py
                     ╔══════════════════════════════════════════════╗
                     ║ Postgres  one row per block per (snapshot,    ║
                     ║           run), the predicate tree beside it  ║
                     ╚═══════════════════════╤══════════════════════╝
                                             │ store.py, per request
  a patient Case ───▶┌───────────────────────┴──────────────────────┐
                     │ backend/  one image. request time, no model  │
                     │                                              │
                     │   evaluate.py (core/)  the Kleene tree walk   │
                     │   api.py   /check /qualifying /preparations   │
                     └──────┬────────────────┬──────────────────────┘
                            │ JSON, across an origin
                     ┌──────┴───────────────────────────────────────┐
                     │ frontend/ one image. nginx, static, no       │
                     │           credential and no Python           │
                     └───────────────────────┬──────────────────────┘
                                             ▼
                        satisfied | violated | unknown, with the
                        failing clause and the facts still missing

  refresh.yml  monthly   pull, compile, export, load the month
  deploy-api.yml  on push to backend/ or core/   build, roll, verify the API
  deploy-web.yml  on push to frontend/           build, roll, verify the page
```

The database is the seam. `compile/` writes an export and never serves;
`backend/` queries Postgres and never compiles; the two never import each other,
which is why a data change needs no deploy and a deploy recompiles nothing.

Three compilers behind one `compile_block(block) -> Limitatio` seam:
`compiler/rules.py` (regex, no model), `compiler/llm.py` (Apertus) and
`compiler/replay.py`, which rebuilds predicates from a scored predictions file
with no model and is what produced the deployed artifact. `llm.py` selects
between two transports: `compiler/remote.py` (the hosted endpoint through the
official OpenAI client) and `compiler/agent.py` (Pydantic AI, which forces the
named tool call this endpoint needs, and whose failures are counted separately
because it drops a unit where `remote.py` salvages a cut-off prefix). A run is
named rather than configured — `experiments.toml` holds one table per run and the
predictions file records which table produced it, with what it lost.

`eval/audit.py` writes one record per model call: the input, the untouched
answer, what validated, every guard stage replayed, the final predicate and the
annotation. The parse and the guards are pure, so it rebuilds from stored
answers with no model, which is what separates a model error from a
post-processing one.

Why a database for 2,255 rows, which is not scale: the questions that matter are
what changed between two publications and which text was in force on a given
treatment date. That is slowly-changing-dimension data with an audit
requirement, so `snapshot` and `compiler_run` are part of a record's identity and
a month is loaded beside its predecessors rather than over them. The serving
tier resolves the current snapshot per query, which is what lets a refresh land
without a deploy.

A Delta table on ADLS held that role until December 2026 and the lakehouse
argument above was written for it. It was removed: the export it produced had to
be loaded into Postgres to be served anyway, so time travel was being paid for
twice and queried never. The month-over-month questions moved to
`snapshot`, and `delta-rs` left the dependency list. Nine `pred_*` tables projected
each condition kind into its own columns until they went the same way, for the
same reason: `store.py` reads `payload`, nothing queried the projection, and a
second copy of a decoded value that nobody reads is one free to drift from the
copy that serves. `predicate` keeps the tree (kind, span, polarity and
parent), which is what makes the corpus queryable by kind without duplicating a
single decoded field.

## Data

The whole Spezialitätenliste comes from an open JSON API, no auth:

```
https://epl.bag.admin.ch/api/sl/public/medicinal-products?page=1&size=100
```

Pages are 1-indexed and `size` silently caps at 100, so the full list is 34
pages: 3,372 preparations, 1.6 MB gzipped and 15.9 MB as JSON.

Every row below is what `uv run limitatio-eval` prints over the current
snapshot, so it can be reproduced rather than taken on trust.

```
limitation blocks as served              4953
records (trademark, code, text)          2255
distinct texts compiled                  1598
rejected on an unverifiable span            0
predicates no patient can satisfy           3
conditions dropped by a vocabulary         11
records with >=1 condition               1173 (52%)
mean span coverage                        7.0%
median span coverage                      5.1%
```

The three unsatisfiable predicates are reported by `contradictions()` and not
gated, so they are in the served artifact: each is a `prior_therapy` requiring
at least one prior line and at most zero, which refuses every patient and looks
exactly like a strict block from the outside.

The rules claim about a fourteenth of the block, which is the gap a compiler
closes and the number it is reported against. It is measured over the whole
block as of 2026-12-17, not over condition-routed segments: the LLM compiler is
no longer routed, so filtering the denominator by a cue list would measure each
compiler against a different text. The figure was 9.6% under the old
denominator and the two are not comparable.

Conditions compose. A preparation carries a general block, coded `.XX`, whose
duties apply on top of whichever indication block matches, plus one block per
indication with its own code, dose and validity window. 54 blocks reference
another preparation's Limitatio, so the predicate table is a graph rather than a
forest, in 54 places.

That number was 1,162 here until it was checked, which is a worked example of
this repo's own rule. 1,162 is how many blocks contain the *word*
"Limitation" or "Limitierung", most of them saying "gemäss Limitation" about
their own listing; 54 is how many `route.CROSS_REF` actually routes. A
substring count had been promoted to a claim about the data model.

## Usage

```bash
uv sync                                     # all three workspace members
uv run limitatio-pull                       # SL -> data/sl-YYYY-MM.json.gz
uv run limitatio-atc                        # -> data/atc-drugs.json, the drug vocabulary
uv run limitatio-build                      # -> data/predicates-YYYY-MM.json.gz
uv run python db/load.py data/predicates-YYYY-MM.json.gz   # -> Postgres
uv run pytest -q
uv run limitatio-eval                       # scoreboard, writes EVAL.md
LIMITATIO_DB_URL=... uv run uvicorn limitatio.api:app --reload
```

`LIMITATIO_DB_URL` is required: the API reads compiled predicates from Postgres
and every route, `/healthz` included, answers 500 without it. `db/schema.sql`
creates the tables. `.env.example` documents it and the rest; copy it to `.env`,
which is gitignored.

Snapshots and artifacts are found through `LIMITATIO_DATA`, defaulting to
`data/`, so an installed wheel behaves like a checkout.

```bash
LIMITATIO_RUN=dx uv run limitatio-predict --compiler llm   # 70B, diagnosis per block
uv run limitatio-score eval/preds-dx-s2.json --against eval/preds-api8b-s2.json
uv run limitatio-audit eval/preds-dx.json                  # input, answer, each guard stage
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
- **Closed value spaces for `lab_value` and `risk_profile`**, the two kinds
  still taking free text. `prior_therapy` is closed against the drug
  vocabulary, which is what merging `line_of_therapy` into it made possible;
  these two have a nameable vocabulary to close against the same way.
- **Concept linking**, mapping free text like "zielgerichtete Therapie gegen
  VEGF" onto ATC codes. Deferred because a mapping error yields a confident
  verdict with a valid span attached, which the span guard cannot catch, so it
  needs its own check first.
- **Point-in-time serving.** Coverage is judged against the Limitatio in force
  on the date of prescription. `snapshot` keeps every month that has been
  loaded, but `store.CURRENT` always takes the newest, so "was this covered in
  March" is a question the schema can answer and the API cannot ask yet.

[^legal]: Art. 52 KVG (SR 832.10) makes the obligation to pay reach only drugs
    on the SL and used within their Limitierung. Art. 73 KVV (SR 832.102) lets
    the BAG attach one, confined to quantity or medical indications. The
    practice, including the **L** marking, is in the BAG's [Handbuch betreffend
    die Spezialitätenliste](https://www.bag.admin.ch/dam/de/sd-web/eWqYyGMBwYb0/handbuch-betreffend-die-spezialitaetenliste-gueltig-ab-1-1-2025.pdf).
    Art. 71a-d KVV govern cost-coverage requests outside a Limitierung; Art. 38b
    KLV assigns the benefit assessment to the Vertrauensarzt, which this
    deliberately does not touch.
