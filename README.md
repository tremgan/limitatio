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
Art. 71a-d KVV, whether they need to file one at all and what it has to contain.

## State

The rule-based compiler, the Apertus compiler and the whole evaluation path all
work on the live corpus. Both sit behind the same `compile_block(block) ->
Limitatio` seam, selected with `limitatio-build --compiler llm`, and the model
runs against a hosted endpoint rather than local weights, so compiling needs
neither a GPU nor the `model` extra.

Scored against 50 blocks and 144 conditions in `eval/gold.json`, which was
written by a model. **Read every number below through that.** Reviewed block by
block against the German it comes back roughly half an annotation: about 124
conditions missing, 28 of the 144 wrong. Exclusions are the worst of it -- 8 of
144 carry `negated`, and the two blocks that say `wird nicht vergütet` outright
carry none between them -- so the silent-approval count, the one number this
design is built around, is measured against labels that largely do not record
refusals. Recall in particular is measuring the annotation as much as the
compiler. `limitatio-annotate` builds a Label Studio project to fix that, and
until a person has, no comparison here is load-bearing.

`det` scores whether the clause was noticed, `exact` whether the decoded fields
and polarity agree too, and `safe` is the share of blocks where
*every* annotated condition was found, since one miss is what becomes a wrong
"covered":

```
                            det F1              exact F1          safe
baseline  rules            40.6 [30.8, 49.5]   40.6 [30.8, 49.5]   6%
Apertus-8B  per clause     45.9 [38.6, 53.8]   33.2 [26.1, 40.8]  30%
Apertus-70B per clause     51.5 [43.8, 59.5]   39.6 [31.5, 48.0]  28%
Apertus-70B + diagnosis    64.0 [57.8, 70.7]   52.8 [44.4, 61.0]  48%
  unioned with the rules   67.1 [60.4, 74.2]   58.4 [48.7, 67.8]  48%
  through Pydantic AI      58.5 [52.5, 65.7]   49.2 [42.0, 57.4]
```

The last row trades precision for recall rather than beating the one above it:
every object the model writes now validates, so answers that used to be
discarded as malformed survive, and on balance those were the wrong ones.
Dropping only the conditions the span guards name, instead of the whole
predicate, recovers most of the precision.

Two configurations were tried and rejected, both worth knowing. Handing the
model the **whole block** instead of clauses costs 19.4 recall points
[-27.1, -11.9] and decays with length -- 69 per cent recall under 400
characters, 30 above 3200 -- so the unit size is what the recall rests on.
Keeping the **router but not the splitter** costs 16.0, which says the same
thing from the other side: the structure parser is load-bearing, and the
router's filtering is worth a further 3.5 recall and 8.4 precision on top.

Intervals are a cluster bootstrap over blocks, and two compilers are compared
with a paired bootstrap on the difference rather than by eyeballing two
overlapping intervals (`limitatio-score X --against Y`).

### What would make it useful

F1 is not the target, because the two errors are not worth the same. A **missed**
condition becomes a confident wrong "covered" -- the one failure that could cost
a patient their coverage. An **extra** condition becomes another `unknown`,
which surfaces as one more fact the request has to document: an annoyance, and
one a physician can dismiss at a glance. So recall is the safety metric and
precision is the patience metric, and they get different bars.

The unit that matters is the **block**, not the condition. A predicate is only
safe if *every* condition in its block was caught, so at 2.88 annotated
conditions per block, per-condition recall compounds:

| blocks fully caught | per-condition recall needed |
|---|---|
| 50% | 78.6% |
| 80% | 92.5% |
| 90% | 96.4% |
| 99% | 99.7% |

That arithmetic decides what the product can honestly claim.

| | recall | precision | what it can say |
|---|---|---|---|
| **Drafting aid** (the goal) | **≥ 90%** | **≥ 70%** | Surfaces the clauses and the missing facts; never asserts coverage. ~75% of blocks complete, so a reviewer verifies a list instead of re-reading the prose. Under ~0.7 extra conditions per block. |
| **Authority** (not the goal) | ≥ 99.7% | high | States coverage itself. Out of reach, and it is also where a tool stops being a drafting aid and starts being a medical device. |
| **Today** (best measured) | 79.2% [72.4, 85.6] | 46.3% [40.0, 55.0] | 48% of blocks complete. Measured against an annotation that is itself missing about 124 conditions, so the true recall is lower. |

Two readings follow. Recall is the binding constraint and is ~15 points short,
while precision is ~9 short, which is why work aimed at recall is worth more
than work aimed at precision even though precision is the lower number. And
below roughly 80% recall more than half of blocks are missing something, so the
user has to re-read the full text anyway and the tool has saved nothing -- that
is the floor the current 75% is sitting just under, and crossing it is the next
milestone that changes what the thing is for.

Misses also cluster: at 75% recall, independent misses would leave 38% of blocks
complete and the measured figure is 48%, so the gap is concentrated in fewer
blocks than chance -- which is the shape you want, because it means a minority of
blocks are the problem rather than every block being slightly wrong.

Given that recall is what has to move, two findings shaped the current design.
**Model size does not buy it** -- 70B against 8B on the same blocks moved
precision +7.9 [+2.2, +13.8] and recall -0.2 [-12.6, +11.6], so 8.75x the
parameters hallucinates less and reads no more. **Taking an obligation away
from a call does:** asking for the disease in its own call instead of once per
clause moved detection f1 +12.6 [+4.7, +21.6] and recall +11.4 [+1.3, +22.4],
with diagnosis going from 47.8/44.9 to 83.0/89.8 precision/recall.

The rules and the model fail in opposite directions -- the rules are precise and
blind, the model complete and sloppy -- which is why the union of the two leads
on both columns and is the compiler of record.

## The vocabulary

Ten condition kinds, and they are the whole contract: a compiler may say
nothing else, because anything else fails validation and is dropped. Under
local vLLM the schema also constrained the logits, so an invalid kind was
unreachable; the hosted endpoint accepts `response_format` and ignores it, so
that guarantee does not hold there and the schema is a filter after the fact
rather than a constraint during. Measured over 50 blocks, a quarter of what the
model wrote failed validation that way, including kinds that do not exist. One real block, with each compiled condition tinted in the colour of its
kind and ruled underneath it. The five kinds this block does not use are listed
greyed out, named but with nothing parsed.

![A Spezialitätenliste limitation block with every compiled condition highlighted in the colour of its kind, and a legend giving each kind's meaning and decoded value](docs/condition-vocabulary.svg)

Three things in that picture are the design rather than the illustration.

**Every condition carries the characters it came from.** The tint marks the
`span`, stored on the condition and checked against the source: a span that is
not a literal substring rejects the whole compile. It is the hallucination
guard, the label-free recall measure and the citation a physician checks, which
is why it rides along instead of being discarded after parsing.

**Two stacked rules are two conditions reading the same words differently.**
"mindestens zwei Therapien" takes a neutral tint and two rules, rose over
emerald: it is a `line_of_therapy` -- at least two treatments before this, so
this is third line -- and the opening of a `prior_therapy` that runs on through
"inklusive Lenalidomid und einen Proteasom-Inhibitor" naming which drugs and
demanding they failed. Neither reading is wrong and neither contains the other.
Colouring the overlap itself was tried, and whether as a blend or as a split it
either invented a third colour or cut a line through the middle of the
letters.

**A kind is not a tag on the text, it is a decode.** `erwachsenen Patienten`
becomes `min_years 18`, `mindestens zwei Therapien` becomes `min_line 3`,
`395 mg alle 3 Wochen` becomes a rate the evaluator can compare a planned dose
against. The German is the evidence; the decoded field is what a case is judged
on. Where a kind's values are closed -- `severity` against the published scales,
`prescriber_specialty` against the specialty list -- the vocabulary is enforced,
because a kind with an open value space becomes the one a model reaches for when
it wants to say something the schema has no room for.

The figure is generated, not drawn: `uv run python docs/vocabulary_figure.py`
rebuilds it from `eval/gold.json`, so it cannot drift from the schema or show
prose the corpus does not contain.

Apertus is the model because of what these texts are. They are Swiss
administrative German and French, written in the register of federal ordinance
prose, and a model that treats German as a translation target reads them worse
than one trained on them as a first language. Apertus is multilingual by
construction rather than by fine-tune, its 15T-token corpus is openly
documented and includes the Swiss legal and administrative web these documents
come from, and the weights, the data and the licence are all nameable -- which
is the difference between a compiled predicate you can defend to a regulator
and one you cannot.

```
limitation blocks as served              4953
records (trademark, code, text)          2255
distinct texts compiled                  1600
rejected on an unverifiable span            0
records with >=1 condition               1138 (50%)
mean span coverage                        9.7%
```

Span coverage is the honest headline: the rules claim about a tenth of the
condition text, which is the gap a compiler has to close and the number it gets
reported against. It is measured over condition-routed segments only, since
counting the price-model and cross-reference prose that no condition should
claim gives a misleadingly low 7.6%.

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

A kind with an open value space becomes the one the model reaches for when it
wants to say something the schema has no room for. Taking `diagnosis` out of
the per-clause pass sent the disease straight into `severity`, which was free
text: 17 of them came back carrying `multiplem Myelom` and `HR-positiv`, none a
grade. `severity` and `prescriber_specialty` are therefore closed against the
published scales and specialty lists, and `compiler.graded` drops a value the
vocabulary does not recognise. A vocabulary beats a prompt rule here, because an
instruction competes with the span for the model's attention and a value the
grammar cannot carry costs it nothing.

Negation is a flag on the condition rather than a `Not` node. Seven of fifty
randomly sampled blocks negate a clause, "Keine vorherige systemische
Behandlung" or "Ohne Therapie mit Checkpoint-Inhibitoren", and every one of
them negates a single clause rather than a group. A flag keeps the schema the
model is constrained to non-recursive, which a `Not` node would not.

Three things stay out of the predicate. Stopping rules such as "abandon at week
twelve if there is no response" are obligations after approval, not entry
conditions. The prior-cost-approval requirement is a procedural flag. The price
model paragraphs are mechanics between the company and the insurer, routed away
by rule before anything tries to read them as patient criteria.

## The parts

Three distributions in a uv workspace, two container images, and the seam
between the halves is a file rather than an import.

```
core/     limitatio-core      the predicate schema and the artifact paths. pydantic, nothing else
compile/  limitatio-compile   pulls the SL, compiles prose to predicates, writes the artifact
serve/    limitatio           reads the artifact, evaluates a case, serves the API
```

The dependency graph is a line: both halves depend on the core and neither
depends on the other. That is why the compile image carries no fastapi and the
serving image carries no torch, and `tests/test_boundary.py` asserts it in both
directions.

```
SL JSON API
   │  pull.py            fetch, flatten to one record per limitation block
   ▼
data/sl-YYYY-MM.json.gz
   │  segment.py         strip markup, split into segments, route by rule
   ▼
segments tagged condition | obligation | payment | cost_approval | transmit | cross_ref
   │  compiler/          baseline rules or Apertus, conditions only
   │  spans.py           verify every span, measure coverage
   │  build.py           reject an unverifiable compile, write the artifact
   ▼
   │  lake.py            MERGE into Delta, prune delistings, export
   ▼
Delta table (local, or ADLS Gen2 via LIMITATIO_LAKE)   ◄── system of record
   │                     time travel answers what changed between publications
   │                     and evaluates against the text in force on a date
   ▼
data/predicates-YYYY-MM.json.gz  ◄── the boundary. nothing crosses it but JSON.
   │  store.py           load and index by trademark
   │
   │  + Case
   ▼
evaluate.py              satisfied | violated | unknown, with the spans for each
   │
   ▼
api.py                   /check, /qualifying, /healthz
```

### `core/src/limitatio_core`

| module | what it does |
|---|---|
| `schema.py` | The ten condition types the live texts use, each with a `negated` flag, the `all_of` and `any_of` nodes, the three non-predicate buckets, and the `Case`. The contract both halves share, and the only thing they share. |
| `paths.py` | Where snapshots and artifacts live, relative to the working directory. Shared because the compiler writes the name the serving tier reads, and the two must agree without importing each other. |

### `compile/src/limitatio_compile`

| module | what it does |
|---|---|
| `pull.py` | Pulls the Spezialitätenliste from the ePL API, writes a dated gzipped snapshot, and flattens the nested response to one record per limitation block with its product context. `limitatio-pull`. |
| `segment.py` | The deterministic half of parsing. Strips real HTML tags only, splits on the markup, and routes each segment to one of six buckets by regex. No model runs before this point, and it is why the model later sees sentences instead of documents. |
| `compiler/baseline.py` | The rules compiler. High precision, deliberately low recall, and it exists both to make the pipeline run without a model and to be the number a model compiler is reported against. Implements `compile_block(block) -> Limitatio`. |
| `compiler/llm.py` | The Apertus compiler, same signature. One call per unit against the condition schema -- a constraint under local vLLM, only a validation filter against an endpoint that ignores `response_format`. It builds its shell from `baseline.compile_block` and replaces `entry` only, so no model reads the payment or cross-reference prose. The disease is a second call over the whole block with that one obligation, and `Diagnosis` is then absent from the clause pass's grammar rather than merely discouraged in its prompt. A run is a named table in `experiments.toml`. |
| `compiler/remote.py` | One of two model backends: a hosted OpenAI-compatible endpoint through the official client, so the compiler needs neither torch nor vllm. Eight concurrent calls, retried on 429, 5xx and a dropped connection -- one closed socket out of ~450 calls once cost an entire run. |
| `compiler/agent.py` | The other backend, Pydantic AI. Validates inside the agent and forces a *named* tool call, which is the only request shape this endpoint honours: `tools` alone returns prose about calling the tool and `tool_choice: required` is ignored. Schema adherence goes from 75 to 100 per cent. Selected with `backend = "pydantic_ai"` in a run table. |
| `annotate.py` | Builds a Label Studio project for reviewing the gold set: a labelling interface with one colour per kind and per-region fields that appear only for the kind selected, and tasks carrying the current labels beside the compiler's own output, so the work is reviewing a diff. `limitatio-annotate`. |
| `compiler/audit.py` | One record per model call -- the input, the untouched answer, what validated, every guard stage replayed, the final predicate and the annotation. The parse and the guards are pure, so it rebuilds from stored answers with no model. `limitatio-audit`. |
| `compiler/eval.py` | The scoreboard both compilers are reported against. Prints the table, writes `EVAL.md`, exits non-zero on a rejected compile or a condition yield below 40 per cent, which is what makes it a CI gate. `limitatio-eval`. |
| `spans.py` | The two guards. `verify()` finds any condition whose span is not a verbatim substring of the source, which catches invention. `coverage()` reports the share of condition text claimed by some span, which catches omission, and neither needs a label. |
| `build.py` | Compiles every block, drops and counts any predicate with an unverifiable span rather than repairing it, writes the Delta table and the export. `limitatio-build`. |
| `lake.py` | Delta Lake through delta-rs. `upsert_raw()` appends the publication's raw HTML to bronze. , so no Spark and no JVM. `upsert()` MERGEs on `(trademark, indication_code, text_hash)` and prunes rules absent from the publication, which is how a delisting is detected, refusing to prune if the source has shrunk below 80 per cent in case a pull half failed. `changed_between()` answers what moved between two publications by time travel. `export()` writes the gzipped artifact the serving tier reads. |

### `serve/src/limitatio`

| module | what it does |
|---|---|
| `store.py` | Loads the compiled artifact and indexes it by trademark. If the artifact is missing that is a deployment error, not something to fix by compiling at startup. |
| `evaluate.py` | Kleene three-valued evaluation of a predicate against a case, plus `report()`, which returns the verdict together with the violated spans and the missing ones. |
| `synth.py` | Builds satisfying, ablated and contradicted cases from a predicate, for the property test. It can only exercise the evaluator, since cases derived from a predicate are consistent with a misparse. |
| `api.py` | `POST /check` evaluates a case against one preparation's blocks, merging the general `.XX` block's duties into each answer. `POST /qualifying` inverts the question and scans every predicate for the ones a case satisfies, which is the Art. 71a no-alternative test. `GET /healthz` names the loaded artifact. |

### Elsewhere

| path | what it does |
|---|---|
| `eval/cases/` | Cases written by reading the prose. The only ones that test the compiler rather than the evaluator. |
| `tests/test_lake.py` | The two properties that justify a lakehouse table over a pair of JSON files: a changed rule becomes a new version with the superseded text still readable at its own version, and a delisting is detected. Plus the guard against a truncated pull emptying the table. |
| `tests/test_boundary.py` | Asserts the dependency graph stays a line: serving never names the compiler or a model library, the compiler never names the serving package, the core reaches into neither, and neither distribution declares the other. The boundary is enforced, not just intended. |
| `Dockerfile` | The serving image. No model, no weights, no credentials, no GPU. 300 MB. The only image: the compile half ships as a wheel. |
| `.github/workflows/` | `ci.yml` runs ruff, pytest and the eval gate. `refresh.yml` is a monthly cron that pulls, recompiles and opens a pull request if anything moved. |

Four boundaries are worth defending if anyone asks. Segmentation is separate
from extraction because markup is free and reliable while a model is neither.
Compiling is separate from evaluating because one is an offline cost per
changed text and the other is a per request guarantee that has to be
reproducible. The span rides on every condition rather than being discarded
after parsing, because it is simultaneously the hallucination guard, the recall
measure and the citation a physician needs. And the two halves are separate
distributions over a shared core because the compile image will carry vLLM and
CUDA, which has no business on the machine that holds patient data, while the
serving image has no business carrying a schema it cannot agree on.

## One block, end to end

`Cabometyx 20708.02`, the first-line combination indication, traced through
`baseline.compile_block`. It exercises every route, so it is the example worth
reading.

**Stage 0.** One record out of `pull.blocks()`.

```json
{ "trademark": "Cabometyx", "mpid": "a5bc2cab-fd3e-4cc7-a50c-884afb2dd9ce",
  "dosage": "Filmtabl 20 mg", "indication_code": "20708.02",
  "valid_from": "2026-07-01", "valid_to": "2029-06-30",
  "description": "<1496 chars of HTML>" }
```

```html
<b>1L RCC in Kombination mit Nivolumab</b><br>
(mit Preismodell)<br>
In Kombination mit Nivolumab für die Erstlinienbehandlung des fortgeschrittenen (nicht
resezierbaren oder metastasierenden) Nierenzellkarzinoms bei Erwachsenen mit
intermediärem/ungünstigem Risikoprofil. Die maximale Dosierung von CABOMETYX beträgt
40 mg täglich.<br>
<br>
Die Firma Ipsen Pharma Schweiz GmbH erstattet dem Krankenversicherer, ... [590 chars]<br>
Eine Vergütung von CABOMETYX kann nur mit dem Kombinationspartner Nivolumab ... [470]<br>
<br>
Folgender Code ist an den Krankenversicherer zu übermitteln: 20708.02<br>
```

**Stage 1, `plain()`.** 1,496 chars of HTML to 1,449 chars of text. Tags
dropped, entities unescaped, whitespace collapsed, and any raw `<` in a
clinical threshold left alone.

**Stage 2, `titles()`.** `["1L RCC in Kombination mit Nivolumab"]`

**Stage 3, `segments()`.** Six strings, which is the step that means no model
ever reads a document.

```
[0]  35  1L RCC in Kombination mit Nivolumab
[1]  17  (mit Preismodell)
[2] 263  In Kombination mit Nivolumab für die Erstlinienbehandlung ... 40 mg täglich.
[3] 590  Die Firma Ipsen Pharma Schweiz GmbH erstattet dem Krankenversicherer, ...
[4] 470  Eine Vergütung von CABOMETYX kann nur mit dem Kombinationspartner Nivolumab ...
[5]  69  Folgender Code ist an den Krankenversicherer zu übermitteln: 20708.02
```

**Stage 4, `route()`.** Regex only, and the matched string is what decides.

```
[0] -> condition      fallthrough, no rule matched
[1] -> condition      fallthrough, no rule matched
[2] -> condition      fallthrough, no rule matched
[3] -> payment        'erstattet dem Krankenversicherer'
[4] -> cross_ref      'Kombinationspartner'
[5] -> transmit       'Code ist an den Krankenversicherer zu übermitteln: 20708.02'
```

**Stage 6, `_conditions()`,** on the three condition segments only. Segment [1]
yields nothing, segment [0] yields one condition, and segment [2] yields five:

```json
{"span": "maximale Dosierung von CABOMETYX beträgt 40 mg täglich", "kind": "dose_ceiling", "mg": 40.0, "per": "day"}
{"span": "Erwachsenen", "kind": "age", "min_years": 18.0, "max_years": null}
{"span": "Erstlinienbehandlung", "kind": "line_of_therapy", "min_line": 1, "max_line": 1}
{"span": "In Kombination mit Nivolumab", "kind": "combination_partner", "partner": "Nivolumab"}
{"span": "intermediärem/ungünstigem Risikoprofil", "kind": "risk_profile", "any_of": ["intermediär", "ungünstig"]}
```

**Stage 7,** the assembled `Limitatio`. `entry` is `all_of` over six conditions,
plus the non-predicate buckets:

```json
"obligations": [],
"payment":    [{"span": "Die Firma Ipsen Pharma Schweiz GmbH erstattet ... [590 chars]"}],
"cross_refs": [{"span": "Eine Vergütung von CABOMETYX kann nur ... [470 chars]", "partner": ""}],
"requires_cost_approval": false,
"transmit_code": "20708.02"
```

**Stage 8, the guards.**

```
spans.verify()                            -> []        no invented spans
spans.coverage(entry, full text)          -> 14.29%
spans.coverage(entry, condition segments) -> 56.47%    the honest denominator
```

**Stage 9, `report()`.** The other half of the input: a 61 year old on
second-line treatment after nivolumab failed, with no combination partner
planned, at 60 mg daily.

```json
{ "age_years": 61,
  "line_of_therapy": 2,
  "combination_partners": [],
  "planned_dose_mg": 60,
  "planned_dose_per": "day",
  "prior_therapies": [{"name": "Nivolumab", "outcome": "failed"}] }
```

`combination_partners` is `[]` and not absent: the request states there is no
partner, which is a violation. A field left out would read as unknown instead,
and the risk profile below is exactly that case.

Judged against segment [2], the one clause carrying every span in the answer:

> In Kombination mit Nivolumab für die Erstlinienbehandlung des fortgeschrittenen
> (nicht resezierbaren oder metastasierenden) Nierenzellkarzinoms bei Erwachsenen
> mit intermediärem/ungünstigem Risikoprofil. Die maximale Dosierung von CABOMETYX
> beträgt 40 mg täglich.

```json
{ "verdict": "violated",
  "violated": ["in Kombination mit Nivolumab",
               "maximale Dosierung von CABOMETYX beträgt 40 mg täglich",
               "Erstlinienbehandlung",
               "In Kombination mit Nivolumab"],
  "missing":  ["intermediärem/ungünstigem Risikoprofil"] }
```

Four clauses contradicted, and the risk profile reported as missing rather than
failed, because the case never stated one. That distinction is the point of the
three-valued logic.

### What this trace exposes

Open defects, in the order they are worth fixing.

1. ~~Coverage uses the wrong denominator.~~ **Fixed.** It measured against the
   whole block, including the refund paragraph and the cross-reference, which no
   condition should ever claim. On this block that reads 14.29% against 56.47%
   over condition-routed text. Corpus-wide the correction is smaller than this
   block suggests, 7.6% to 10.3%, because most blocks carry no price-model
   prose. `build.condition_text()` now supplies the denominator.
2. **The bolded title routes as a condition.** Segment [0] is a heading and it
   produced a duplicate `combination_partner`. `titles()` already finds bold
   runs, but `route()` sees plain text by then and cannot tell.
3. **`(mit Preismodell)` routes as a condition and fires nothing.** It is a
   marker that should set a `price_model` flag, and since the API's structured
   `priceModel` field is null on every block, the prose is the only source and
   that information is currently dropped.
4. **`cross_refs[0].partner` is empty.** The partner regex expects "in
   Kombination mit X" and this segment says "mit dem Kombinationspartner
   Nivolumab", so the graph edge is recorded with no destination.
5. **`1L` and `2L+` title abbreviations** are a separate vocabulary the
   line-of-therapy rules only partly cover. It did not matter here because
   segment [2] spells out `Erstlinienbehandlung`.

## Storage

**No data lives in this repository.** `data/` is ignored. The one tracked
sample is `tests/fixtures/sl-sample.json.gz`, 34 KB, which exists so CI never
calls the federal API.

| | where | why |
|---|---|---|
| `sl_raw` | Delta, bronze | The exact HTML the authority served, one row per block per publication, append only. A compile from a year ago can be reproduced and re-verified against its own input, and this is what made the greedy tag-stripping bug visible, since the plain text alone does not show what was eaten. |
| `predicates` | Delta, silver | Compiled predicates, the system of record. MERGE on the rule identity so an unchanged Limitatio does not churn, pruned so a delisting surfaces, time travel so a superseded text stays readable at the date it applied. |
| `predicates-YYYY-MM.json.gz` | build output | The serving export, 0.36 MB. Not committed, not in the lake, derived from silver. |

Local path by default, ADLS Gen2 via `LIMITATIO_LAKE`, read from Databricks.

Why a lakehouse for 2,255 rows, which is not scale: the questions that matter
are what changed between two publications and which text was in force on a
given treatment date. That is slowly-changing-dimension data with an audit
requirement, and MERGE plus time travel is what Delta is for. It is written
through delta-rs, so there is no Spark, no JVM and no cluster, and the same
code writes a local directory in development and ADLS in Azure.

The serving tier never queries the table. It reads the export, because a
request-time query against a lakehouse trades a guarantee for a network call,
and because the machine holding patient data should not hold storage
credentials.

### Viewing it

```python
from deltalake import DeltaTable

dt = DeltaTable("data/lake/predicates")          # or the abfss:// URI
dt.to_pyarrow_table(engine="datafusion")         # current version
DeltaTable("data/lake/predicates", version=0)    # as it was
dt.history()                                     # every publication
```

Do not read the parquet files directly. After one MERGE the directory holds
4,510 rows for a 2,255 row table, because the superseded files are still on
disk until a VACUUM. Go through the Delta log.

The API also serves its own OpenAPI UI at `/docs`, and `GET /healthz` names the
artifact it loaded.

## Data

The whole Spezialitätenliste comes from an open JSON API, no auth:

```
https://epl.bag.admin.ch/api/sl/public/medicinal-products?page=1&size=100
```

Pages are 1-indexed, `size` silently caps at 100, so the full list is 34 pages
and about 7 MB. Each pull writes a dated snapshot under `data/`, which is
ignored, and lands the same publication in the `sl_raw` bronze table, which is
where a superseded text stays readable. `changed_between()` answers what moved
between two publications, and `validFrom`/`validTo` let a case be evaluated
against the text that applied on the treatment date.

Conditions compose. A preparation carries a general block, coded `.XX`, whose
duties apply on top of whichever indication block matches, plus one block per
indication with its own code, dose and validity window. 1,162 blocks reference
another preparation's Limitatio, so the predicate table is a graph and not a
forest.

## Usage

```bash
uv sync                                  # installs all three workspace members
uv run limitatio-pull                      # SL -> data/sl-YYYY-MM.json.gz
uv run limitatio-build                      # -> Delta table + data/predicates-YYYY-MM.json.gz
uv run pytest -q
uv run limitatio-eval                      # scoreboard, writes EVAL.md
uv run uvicorn limitatio.api:app --reload
```

Snapshots and artifacts are found through `LIMITATIO_DATA`, defaulting to `data/`
under the working directory, so an installed wheel behaves the same as a
checkout.

```bash
docker build -t limitatio-serve .
docker run -p 8000:8000 limitatio-serve
```

Serving is the only thing that ships as an image. Compiling runs from the
wheel, on a GitHub runner for the monthly refresh and wherever the model is for
a model compiler. A run is named rather than configured: `experiments.toml`
holds one table per run, the predictions file records which table produced it,
and a table that sets `base_url` runs against a hosted endpoint instead of
loading weights, which needs neither a GPU nor the `model` extra.

```bash
LIMITATIO_RUN=dx uv run limitatio-predict --compiler llm      # 70B, diagnosis per block
uv run limitatio-score eval/preds-dx.json --against eval/preds-baseline.json
```

`--against` is a paired bootstrap on the difference over the same blocks, which
is the only comparison between two compilers worth reporting.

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

- A gold set a *person* has reviewed, which is the only thing blocking every
  number in **State**. A model-driven review has been done and is damning --
  about 124 missing conditions against 144 present -- but the reviewers were
  models too, so it is a defect list for a clinician to adjudicate, not a
  replacement. `limitatio-annotate` sets that up. `eval/gold.json` holds 50
  blocks and 144 conditions and `eval/cases/` 20 cases, all written from the
  prose and all marked `reviewed: false`. A model compiler cannot be reported
  against labels another model produced.
- Closed value spaces for `prior_therapy` and `line_of_therapy`. `severity` and
  `prescriber_specialty` are closed against published vocabularies, which is
  what stops a kind absorbing whatever the schema forbids elsewhere; these two
  are still open and are the weakest kinds left, at 20.7 and 31.6 per cent
  precision.
- Concept linking, mapping free text like "zielgerichtete Therapie gegen VEGF"
  onto ATC codes from the `/filters` endpoint. This is the weakest part of the
  design: a wrong mapping yields a confidently wrong verdict with a perfectly
  valid span attached.
- No database. 2,255 records over 1,600 distinct texts fit in memory and the
  inverted query is a linear scan. Revisit if the predicate table outgrows a
  process.

---

<sub>**Legal basis.** Art. 52 KVG (SR 832.10) makes the obligation to pay reach
only drugs on the SL and used within their Limitierung. Art. 73 KVV
(SR 832.102) is the clause that lets the BAG attach one, and confines it to
quantity or medical indications. The practice, including the **L** marking, is
set out in the BAG's [Handbuch betreffend die
Spezialitätenliste](https://www.bag.admin.ch/dam/de/sd-web/eWqYyGMBwYb0/handbuch-betreffend-die-spezialitaetenliste-gueltig-ab-1-1-2025.pdf).
Art. 71a-d KVV govern cost-coverage requests outside a Limitierung; Art. 38b
KLV assigns the benefit assessment to the Vertrauensarzt, which this
deliberately does not touch.</sub>
