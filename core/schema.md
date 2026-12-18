# The predicate contract

`limitatio_core.schema` is the only module both halves of this project import.
`compile/` fills it and `backend/` reads it, so every decision here is a decision
about what the whole system can say. This file explains the shape and why it is
that shape; the field docstrings in `schema.py` carry the measurement behind
each individual one.

## What a compiled limitation is

```
Limitatio
  trademark, indication_code, valid_from, valid_to, text   the record's identity
  entry: Node | None                                       the predicate
  obligations, payment, cross_refs, requires_cost_approval  prose kept, never extracted
```

`entry` is the whole claim about who qualifies. A compiler fills it and nothing
else; `route.record` fills the rest by routing the markup.

A `Node` is a predicate, an `AllOf`, or an `AnyOf`. There is no `Not` node:
negation is a flag on the predicate, because the texts negate single clauses
and never groups — measured at 7 of 50 blocks, every one a single clause.

## Three values, and the middle one is the product

```
True   the case satisfies the clause
False  the case violates it
None   the case is silent, so the request is incomplete on this point
```

`None` is not a failure mode, it is the deliverable. Art. 71d para 3 only starts
the insurer's two-week clock once a request is complete, so the list of missing
facts is what a physician actually needs. Every design choice below follows from
this: an extra `unknown` costs a line of paperwork, a wrong `satisfied` can cost
a patient their coverage, and the two are not weighed equally.

The consequence is that **abstaining is often the right answer and not a gap**.
A schema that cannot express a claim returns `unknown` for the block, which is
the designed behaviour. A schema that expresses a claim *wrongly* returns a
verdict, and that is the defect worth spending on.

## The ten kinds

| kind | the claim | the `Case` field it reads |
|---|---|---|
| `diagnosis` | the disease the drug is reimbursed for | `diagnosis` |
| `age` | a bound on the patient's age, below, above or both | `age_years` |
| `severity` | a stated stage or grade, over a closed vocabulary | `severity` |
| `prior_therapy` | what came before: names, a count, an outcome, a look-back window | `prior_therapies`, `line_of_therapy` |
| `combination_partner` | a drug this one must be given with | `combination_partners` |
| `monotherapy` | the drug alone, with no partner at all | `combination_partners` |
| `prescriber_specialty` | who may prescribe, and where | `prescriber_specialty`, `institution` |
| `risk_profile` | a named risk stratum | `risk_profile` |
| `dose_ceiling` | a maximum dose with its period | `planned_dose_mg`, `planned_dose_per` |
| `lab_value` | a measured threshold, as analyte, op, value, unit | `lab_values`, `lab_units` |

Each decides itself, in `schema.py`, next to the fields it reads. Nothing in
`evaluate.py` is kind-specific: it walks the tree and keeps the trace.

## The design choices, and what each one cost

**A predicate that restricts nothing is refused rather than compiled.** Seven
kinds refuse construction when empty, and `age` joined them: an age with neither
bound is true of every patient who states one, so as a block's only condition it
is an unconditional approval that no span check can see — the span is real prose
and only the fields are empty. Measured when it was added: zero in the shipped
artifacts and one in each of eight predictions files, so a model emits it about
once per fifty-block run. The rejection is per object, so the rest of the answer
survives and the drop is counted.

**Where the enforcement point matters.** A `model_validator` is absent from
`model_json_schema`, so it never reaches a constrained decoder — it arrives as
English in a retry message. Refusing a *recoverable* shape there trades a wrong
answer for no answer: requiring a negated `prior_therapy` to name its therapy
deleted the exclusions it existed to protect, and cost 10 points of detection F1.
Refusing a *content-free* shape loses nothing, which is why `age` is safe and
that one was not. Before adding a validator, ask which of the two it is.

**One kind, not two, where two encode the same claim.** `line_of_therapy` was
its own kind until it was measured: of 14 annotated line spans only 5 name a
line, the other 9 state a count, and 14 of the 15 cross-kind confusions in the
whole corpus were a model reading one as the other. A line is a count plus one.

**Closed value spaces, so the wrong answer is unrepresentable rather than
forbidden.** `severity`, `risk_profile`, `prescriber_specialty` and the therapy
modalities resolve through `vocab/`. Taking `diagnosis` out of the clause pass
sent the disease straight into `severity` — 17 of them — and the closed
vocabulary is what separated them. An unmatched value resolves to nothing rather
than to a guess, and the drop is counted in `guards.drops()`.

**Every condition carries its verbatim span.** `spans.verify` rejects a span
that is not a literal substring of the source and the whole predicate is dropped
rather than repaired. The rejection count is a quality signal. This is the one
guarantee the rest of the design rests on, so every prompt rule competes with
it: before adding an instruction, ask what it displaces.

**Disjunction lives in the tree, not in a flag on a kind.** The schema expressed
conjunction everywhere and disjunction only where somebody had added a list,
which is the largest single defect found: 68 of 222 misfit entries, and 24 of
50 annotated blocks state more than one independent route to coverage. Where it
cannot say "or" it does not abstain — it refuses every patient, which is where
the unsatisfiable predicates in the shipped artifact come from. "Facharzt *oder*
Universitätsklinik" is therefore two `PrescriberSpecialty` predicates under an
`AnyOf`, not a connective field; one predicate carrying both halves is the
conjunction that Soliris genuinely states.

**`branches` answers what `predicates` cannot.** `predicates` flattens the tree,
which is right for spans, coverage and the trace and wrong for every question
about whether a patient can exist. Two age bands in one conjunction cannot both
hold; the same two in two branches are a drug covered for children and for
adults. `contradictions` and the property-test generator both ask per branch,
and the second one was silent before it did: two routes each carrying an age
made `satisfiable` see a duplicate scalar kind and drop the predicate from the
property test without a word.

**A time relation, because its absence was a wrong answer.** `prior_therapy`
had no notion of time, so a washout compiled as a lifetime exclusion and refused
patients the prose covers. `within_months` bounds the claim and
`PriorTherapyRecord.ended_months_ago` answers it; a therapy the request leaves
undated abstains rather than guessing which side of the line it falls on.

**Silence and emptiness are different facts.** `None` on a `Case` list means the
request did not say; `[]` means explicitly none. Conflating them let a case that
merely recorded a drug satisfy a clause requiring that the drug had failed.
`absence_is_certain` is what each kind uses to say whether a negative is a fact
or a lexical miss, and under negation a lexical miss becomes `unknown` rather
than silently passing.

## What the schema deliberately will not say

Round 1 of the schema-fit pass recorded 222 misfit entries over 50 blocks.
Roughly half of them produce a wrong verdict and were worth fixing; the rest
produce `unknown`, which is the designed behaviour. These are declined on
purpose, not pending:

- **Guards, exemptions and conditional scope** (17 entries) — "this criterion
  applies only where phototherapy is available", "a prior-therapy fact switches
  the entry criteria off", criteria binding one age subgroup. A conditional
  inside the predicate makes the three-valued evaluator indefensible. The block
  should compile its criteria and be *marked* as carrying an exemption, so the
  reviewer is told to read it.
- **Evidence, certainty and clinical judgement** (9) — "proven", in three
  spellings; diagnostic certainty; a prognosis by the treating physician. These
  modify how a claim was established. No case a clinic submits will carry them,
  so a predicate over them is unsatisfiable in practice and would turn these
  blocks into permanent `unknown` for nothing.
- **Cross-block scope** (2) — a preamble binding sibling indication blocks, a
  reference to another preparation's whole limitation. That is a defect in how
  the record is keyed, not in the predicate.
- **A general clinical finding** (33) — biomarkers without thresholds, symptoms,
  signs, pathogens, procedures. The largest shape that buys only abstentions,
  and therefore the largest thing deliberately not built.

Maximal expressiveness is "store the German text", where fit is perfect and
utility is zero. The bar this project argues for is roughly 90 per cent recall
and 70 per cent precision with uncertainty routed to `unknown`; anything that
states coverage itself needs 99.7 and is out of reach, which is the answer to
the medical-device question.

## Changing it

A schema tightening invalidates every predictions file written before it. That
is not a formality: two field tightenings stopped 26 of 33 runs in `eval/` from
loading, and the figures carried for them could not be reproduced. Re-score the
whole table after a change rather than carrying a number across one, and
re-annotate before measuring a model against it.
