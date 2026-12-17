"""Apertus compiler: the same seam as the baseline, with a model behind it.

Runs offline, never at request time. One schema-constrained call per unit, so
the model cannot name a condition kind that does not exist. Apertus is the
choice because the weights, the training data and the licence are all nameable,
which is what makes a compiled predicate defensible, and because the texts are
German and French.

The model is reached over a hosted OpenAI-compatible endpoint rather than
loaded locally, so this module needs no torch and no vllm. The constraint is
therefore only as good as the endpoint's `response_format` support: where vLLM
applied it to the logits with xgrammar and could not emit an invalid field, a
server that declines the schema leaves the answer merely probably well-formed,
which is what `_conditions` and its salvage already assume.

Spans are not checked here. `build.compile_all` runs `spans.verify` and drops
the whole predicate when a span is not verbatim in the source, which is the
quality signal the rejection count reports. Repairing it here would hide that.
"""

import json
import os
import pathlib
import re
import threading
import tomllib
from functools import reduce
from operator import or_
from typing import Annotated, Literal, get_args

from limitatio_core.schema import AllOf, AnyOf, AnyPredicate, Diagnosis, Limitatio
from pydantic import BaseModel, Field, TypeAdapter, ValidationError, create_model
from pydantic_core import PydanticUndefined

from .. import segment, structure
from . import (
    baseline,
    dedupe,
    graded,
    named_therapy,
    negate,
    one_prescriber,
    remote,
    split_partners,
)

RUNS = pathlib.Path(os.environ.get("LIMITATIO_EXPERIMENTS") or "experiments.toml")


def _settings() -> dict:
    """The named run's settings. A run belongs in the repository rather than in
    the shell that submitted the job, so that a number in EVAL.md can be traced
    back to a table in experiments.toml."""
    doc = tomllib.loads(RUNS.read_text()) if RUNS.exists() else {}
    name = os.environ.get("LIMITATIO_RUN") or doc.get("default", "clause")
    runs = doc.get("run", {})
    if name not in runs and runs:
        raise SystemExit(f"no [run.{name}] in {RUNS}; have {sorted(runs)}")
    return runs.get(name, {}) | {"run": name}


CFG = _settings()
RUN = CFG["run"]


def _opt(key: str, default=None):
    """One setting: the environment wins, then the run's table, then the
    default. The environment override is what lets a one-off experiment skip
    both a commit and a rebuilt image."""
    v = os.environ.get("LIMITATIO_" + key.upper())
    return CFG.get(key, default) if v is None else v


def _flag(key: str) -> bool:
    return str(_opt(key, False)).strip().lower() in ("1", "true", "yes")


MODEL = str(_opt("model", "swiss-ai/apertus-v1.5-70b"))
# The endpoint. Apertus runs hosted rather than locally: the 70B is ~140 GB in
# bf16 and ~37 GB at 4 bits, which is more than the hardware to hand can hold,
# and a full eval over the annotated set costs about a quarter of a dollar.
BASE_URL = str(_opt("base_url", "https://api.publicai.co/v1"))
# The one per-experiment thing that would otherwise be baked into the image.
# Point `prompt` at a file to try a variant without rebuilding; the prompt's
# hash lands in the predictions file and in the MLflow run either way.
PROMPT = _opt("prompt") or None
# `point = true` makes the model point at the span instead of copying it.
# 13 per cent of copied spans came back altered -- a typo, a German ss written
# as the eszett Swiss German does not use, an invented <cite> tag, a changed
# declension -- and build.compile_all drops the whole predicate for any one of
# them, which was 15 of 50 blocks. A sliced span cannot be any of those things.
POINT = _flag("point")
# `group = true` re-enables disjunctions. Off by default: on the one block
# it was built for it produced single-member groups, failed to group the
# disjunction it was added for, lost every annotated condition, and the model
# began misspelling spans it had copied verbatim for three runs. Kept so the
# experiment can be repeated once the extraction is steadier.
GROUP = _flag("group")
# `dx_block = true` asks for the disease once per block instead of once per
# clause. Measured on the 70B's 50-block run: 27 of its 57 missed conditions
# were a diagnosis, and 96 per cent of all its misses sat in a clause it was
# shown. 19 of the 27 were in clauses it answered -- handed a sentence carrying
# an age and a disease it returned the age -- and the remaining 8 were bare
# indication titles ("Herpes zoster."), which rule 4 orders the empty answer
# for while the annotation calls them a diagnosis. The disease is one fact
# about the block, not one per sentence, so asking for it per clause both
# competes with the other obligations and contradicts rule 4.
DX_BLOCK = _flag("dx_block")
# What one call is shown. "clause" is the structure parser's leaves and
# introductions; "segment" is the flat split on markup, which is what ran
# before the parser; "block" is the whole plain text in one call, which is the
# control for whether any of the upstream work earns its place.
UNIT = str(_opt("unit", "clause"))
# The output budget, not the context, is what binds. One call per clause emits
# one or two conditions; one call per block has to emit every condition in it,
# and at roughly 75 tokens a condition the 512 that was ample per clause
# truncated the generation for every block over ~1500 characters. The prefix
# before the cut is now salvaged, but a block whose conditions do not fit still
# loses its tail, so the budget has to be set per unit.
OUT = int(_opt("out", 2048))
# Which client puts the request on the wire. "remote" is the hand-rolled
# OpenAI call; "pydantic_ai" validates inside the agent and forces a named tool
# call, which is the only shape this endpoint actually honours. Kept selectable
# so the two can be scored against each other rather than swapped on faith.
BACKEND = str(_opt("backend", "remote"))
# The two concurrency knobs live together because only their product matters:
# it is what the endpoint sees at once, and 429s start well before 64. BLOCKS
# is the one worth widening -- `unit = "block"` makes a single call per block
# and has nothing to overlap within it, which is why 100 serial round-trips
# took 19 minutes against the clause runs' 3.
BLOCKS = max(1, int(_opt("blocks", 4)))
WORKERS = max(1, int(_opt("workers", 8)) // BLOCKS)
NAME = f"llm:{MODEL}"


def _union(keep) -> type:
    """The condition union narrowed to the kinds `keep` accepts.

    Narrowing the grammar and not just the prompt is what worked for the closed
    vocabularies: a kind that is unrepresentable cannot be emitted by the wrong
    pass, where an instruction not to emit it is one more obligation competing
    with the span.
    """
    ms = [m for m in get_args(AnyPredicate)
          if keep(get_args(m.model_fields["kind"].annotation)[0])]
    u = reduce(or_, ms)
    return Annotated[u, Field(discriminator="kind")] if len(ms) > 1 else u


Leaf = _union(lambda k: k != "diagnosis") if DX_BLOCK else _union(lambda k: True)


class Group(BaseModel):
    """"Einer oder mehrere der folgenden" -- a disjunction the patient satisfies
    by meeting any one member."""

    kind: Literal["any_of"] = "any_of"
    of: list[Leaf]


class Extracted(BaseModel):
    """What the model is allowed to say about one segment.

    One level of nesting, not the full `Node`: a group holds conditions and
    never another group. That keeps the schema acyclic, which is what xgrammar
    needs, while letting "one or more of the following" stay a disjunction
    instead of flattening into a conjunction that demands all of them at once.
    """

    # ponytail: a group cannot hold a group, so a disjunction of conjunctions
    # still flattens. None seen in the sample; revisit if gold shows one.
    conditions: list[Leaf | Group] if GROUP else list[Leaf] = []


def _pointing(model: type[BaseModel]) -> type[BaseModel]:
    """The same condition, carrying word indices instead of the text itself."""
    fields = {
        n: (f.annotation, f.default if f.default is not PydanticUndefined else ...)
        for n, f in model.model_fields.items()
        if n != "span"
    }
    return create_model(f"P{model.__name__}", **fields, start=(int, ...), end=(int, ...))


PointedLeaf = Annotated[
    reduce(or_, (_pointing(m) for m in get_args(AnyPredicate))), Field(discriminator="kind")
]


class Pointed(BaseModel):
    """Word indices, so the span is sliced rather than transcribed. The grammar
    bounds them, so an index outside the segment is unrepresentable."""

    conditions: list[PointedLeaf] = []


class DxExtracted(BaseModel):
    """The diagnosis pass's whole answer. One kind, so the grammar cannot let it
    wander into the fields the clause pass is responsible for."""

    conditions: list[Diagnosis] = []


SCHEMA = Pointed.model_json_schema() if POINT else Extracted.model_json_schema()
DX_SCHEMA = DxExtracted.model_json_schema()
LEAF = TypeAdapter(Annotated[AnyPredicate, Field(discriminator="kind")])


def number(seg: str) -> str:
    """"[0]In [1]Kombination ..." -- the index sits next to the word, so the
    model reads it instead of counting to it, which it cannot do."""
    return " ".join(f"[{i}]{w}" for i, w in enumerate(seg.split()))

_DEFAULT_SYSTEM = """You extract coverage conditions from one sentence of the Swiss \
Spezialitätenliste (German or French) and return JSON.

The condition kinds, and the only thing each may mean:
- diagnosis: the disease the drug is reimbursed for.
- age: "Erwachsenen" is min_years 18; "Kindern ab N Jahren" is min_years N.
- severity: a stated disease stage or grade.
- prior_therapy: what came before, as names, a count, or both. "Erstlinien..." \
and "bisher unbehandelt" are min_count 0 and max_count 0, nothing came before; \
"ab zweiter Therapielinie", "2L+" and "mindestens eine vorangegangene Therapie" \
are min_count 1 with no max; "mindestens zwei Therapien" is min_count 2. A \
clause that names the drugs as well puts them in any_of and keeps the count.
- prior_therapy: a treatment required before this one. outcome "failed" for \
Versagen or Progression, "intolerant" for Unverträglichkeit, "either" if unsaid.
- combination_partner: a drug this one must be given with.
- prescriber_specialty: the Fachärzte or institution allowed to prescribe.
- risk_profile: a named risk stratum.
- dose_ceiling: a maximum dose in mg with its period. "alle zwei Wochen" is \
per "week" with per_n 2; "täglich" is per "day" with per_n 1. A treatment \
DURATION is not a dose: "bis zu maximal 24 Monate" and "maximale Anwendungsdauer \
12 Monate" limit how long, not how much, and are not entry conditions at all.
- lab_value: a measured threshold, as analyte, op, value and unit. \
"Thrombozytenzahl < 150 x 109/l" and "NT-pro BNP Konzentration >= 600pg/ml" are \
lab_value, not diagnosis. A diagnosis names the disease; the criteria that \
establish it are lab_value.

Rules:
1. Every condition carries "span": the exact characters it came from, copied \
from the input. Do not normalise, translate, shorten or re-case them.
2. When the sentence says one of several alternatives is enough -- "einer oder \
mehrere der folgenden", "oder", "entweder" -- return them inside one group: \
{"kind": "any_of", "of": [ ...conditions... ]}. Listing them separately means \
the patient must meet all of them at once, which is the opposite of what the \
text says. A group holds conditions, never another group.
3. One condition per distinct claim. Do not restate a claim you have already \
made in this sentence, and give the disease one diagnosis, not one per criterion.
4. Return {"conditions": []} when the sentence states no condition a patient \
can meet. Headings, indication titles, markers like "(mit Preismodell)" and \
price or reporting mechanics all return the empty list. This is the common answer.
5. Extract only what is written. Nothing implied, nothing from medical knowledge.
6. Set "negated": true when the sentence forbids the condition rather than \
requiring it: "Keine vorherige systemische Behandlung", "Ohne Therapie mit \
Checkpoint-Inhibitoren", "Es hat keine vorangehende Behandlung mit \
PARP-Inhibitoren stattgefunden". The condition itself is written normally; the \
flag carries the "not".

Example input:
In Kombination mit Nivolumab für die Erstlinienbehandlung des fortgeschrittenen \
Nierenzellkarzinoms bei Erwachsenen mit intermediärem/ungünstigem Risikoprofil. \
Die maximale Dosierung von CABOMETYX beträgt 40 mg täglich.

Example output:
{"conditions": [
{"kind": "combination_partner", "span": "In Kombination mit Nivolumab", "partner": "Nivolumab"},
{"kind": "prior_therapy", "span": "Erstlinienbehandlung", "min_count": 0, "max_count": 0},
{"kind": "age", "span": "Erwachsenen", "min_years": 18},
{"kind": "risk_profile", "span": "intermediärem/ungünstigem Risikoprofil", "any_of": ["intermediär", "ungünstig"]},
{"kind": "dose_ceiling", "span": "maximale Dosierung von CABOMETYX beträgt 40 mg täglich", "mg": 40, "per": "day", "per_n": 1}
]}"""


_DX_SYSTEM = """You are given the reimbursement text for one drug from the Swiss \
Spezialitätenliste (German or French). Name the disease it is reimbursed for, and \
nothing else.

Return {"conditions": [{"kind": "diagnosis", "span": "...", "any_of": ["..."]}]}.

- "span" is the exact characters the disease name came from, copied from the \
input. Do not normalise, translate, shorten or re-case it.
- "any_of" names the disease. Give it once, with its head noun: \
"rezidivierendem und/oder refraktärem Multiplem Myelom" is one disease, \
Multiples Myelom, not two adjectives. "follikuläres Non-Hodgkin-Lymphom" is \
never "Hodgkin-Lymphom", which is a different disease. Use several entries only \
when the text names genuinely alternative diseases.
- An indication title that is nothing but the disease -- "Herpes zoster.", \
"Kolorektalkarzinom" -- names it. Answer it.
- Name the disease only. Not the stage, not the line of therapy, not the \
patient's age, not the laboratory values that establish the diagnosis, not the \
drugs it is combined with. Every one of those is asked for elsewhere.
- Return {"conditions": []} only when the text names no disease at all.
- Set "negated": true when the text requires the disease to be absent: \
"Es liegt kein aktives, inflammatorisches Mammakarzinom vor."

Example input:
NINLARO wird in Kombination mit Lenalidomid und Dexamethason vergütet zur \
Behandlung von erwachsenen Patienten mit rezidivierendem und/oder refraktärem \
Multiplem Myelom.

Example output:
{"conditions": [{"kind": "diagnosis", "span": "rezidivierendem und/oder \
refraktärem Multiplem Myelom", "any_of": ["Multiples Myelom"]}]}"""


_POINT_RULES = """
The input is numbered word by word. Instead of copying the text of a condition,
give "start" and "end": the index of its first and last word, both inclusive.

Example input:
[0]In [1]Kombination [2]mit [3]Nivolumab [4]fuer [5]die [6]Erstlinienbehandlung \
[7]bei [8]Erwachsenen

Example output:
{"conditions": [
{"kind": "combination_partner", "start": 0, "end": 3, "partner": "Nivolumab"},
{"kind": "prior_therapy", "start": 6, "end": 6, "min_count": 0, "max_count": 0},
{"kind": "age", "start": 8, "end": 8, "min_years": 18}
]}

Never write the words themselves into the answer. The indices are printed next
to each word, so they are read, not counted."""

SYSTEM = pathlib.Path(PROMPT).read_text() if PROMPT else _DEFAULT_SYSTEM
if POINT:
    # Replace the span rule and the copied-span example wholesale: leaving them
    # in would ask for both at once, which is the kind of double obligation that
    # cost span fidelity last time.
    SYSTEM = SYSTEM[: SYSTEM.index("Example input:")] + _POINT_RULES.lstrip()
if not GROUP:
    # drop the grouping rule when groups are unrepresentable, so the prompt does
    # not ask for something the grammar forbids
    SYSTEM = re.sub(r"2\. When the sentence says.*?never another group\.\n", "", SYSTEM, flags=re.DOTALL)
if DX_BLOCK:
    # `_dx` asks for the disease once per block, so it must stop competing with
    # the obligations here. The grammar already forbids it; saying so as well
    # keeps the prompt from describing a kind the answer cannot contain.
    SYSTEM = SYSTEM.replace("- diagnosis: the disease the drug is reimbursed for.\n", "")
    SYSTEM = SYSTEM.replace(", and give the disease one diagnosis, not one per criterion", "")
    SYSTEM += ('\n\nDo not name the disease. It is extracted separately, and "diagnosis"'
               " is not one of the kinds above.")


def _slice(words: list[str], c) -> dict:
    """Word indices back to a span. `segment.plain` collapses whitespace, so
    joining with single spaces reproduces the source exactly."""
    lo = max(0, min(c.start, len(words) - 1))
    hi = max(lo, min(c.end, len(words) - 1))
    d = c.model_dump()
    d.pop("start"), d.pop("end")
    return d | {"span": " ".join(words[lo : hi + 1])}


#: Every answer exactly as the endpoint returned it, before `_conditions`
#: parses it and before split_partners, negate, graded and dedupe touch the
#: result. Without this an error cannot be attributed: a wrong condition in the
#: predictions file may be the model's, or may be something a guard introduced
#: or failed to catch. Appended to, never cleared, so one run is one list.
RAW: list[dict] = []
#: Which block the call being made belongs to. Thread-local because blocks are
#: compiled concurrently: `predict` sets it, `_record` reads it, and the answer
#: lands tagged without either having to thread the hash through `_entry`.
_CURRENT = threading.local()
_RAW_LOCK = threading.Lock()


def set_block(text_hash: str | None) -> None:
    """Name the block whose calls follow, on this thread."""
    _CURRENT.text_hash = text_hash


def _record(entry: dict) -> None:
    entry["text_hash"] = getattr(_CURRENT, "text_hash", None)
    with _RAW_LOCK:
        RAW.append(entry)

#: Answers that only parsed because the tail was dropped. Truncation is a
#: quality signal, not a detail, so it is counted and reported rather than
#: absorbed silently by the salvage below.
TRUNCATED = 0
REJECTED = 0
#: Calls that raised and returned nothing at all. Only the pydantic_ai backend
#: can produce these -- `agent._gather` catches per unit so one lost unit is not
#: the whole run -- and until this existed they were indistinguishable from the
#: model answering "no conditions here": `raw-blockpai` and `raw-routedpai` each
#: hold 4 `IncompleteToolCall`s and `raw-dxpai2` 7 failures, under a predictions
#: file whose meta said `truncated: 0`. The remote backend salvages a cut-off
#: prefix and counts it, so the two backends lose work differently, and any
#: comparison between them has to say so rather than report zero for one side.
#:
#: ponytail: counted, not salvaged. Recovering the partial arguments needs
#: `IncompleteToolCall.tool_call.args` through `_objects`, which is the upgrade
#: if a pai run is ever the one of record.
FAILED = 0


def _objects(raw: str) -> list[dict]:
    """Every whole object in a cut-off `{"conditions": [{...}, {...`.

    Guided decoding that runs out of tokens leaves a prefix: some number of
    complete conditions, then half of one. The prefix is the model's actual
    answer for everything before the cut, so decoding object by object keeps it
    and loses only the fragment. `raw_decode` stops at the first thing that is
    not a complete value, which is exactly the fragment, the closing `]`, or
    the end of the string.
    """
    i = raw.find("[")
    if i < 0:
        return []
    dec, out, i = json.JSONDecoder(), [], i + 1
    while i < len(raw):
        while i < len(raw) and raw[i] in ", \t\r\n":
            i += 1
        try:
            obj, i = dec.raw_decode(raw, i)
        except ValueError:
            break
        out.append(obj)
    return [o for o in out if isinstance(o, dict)]


def _conditions(raw: str, words: list[str] | None = None, model: type | None = None) -> list:
    """One model answer to conditions.

    A truncated generation is the one way guided decoding still yields
    unparseable text. Validating the whole answer then fails, which used to
    drop the block entirely -- 17 of 50 in the block control, every one of them
    a block whose conditions did not fit the output budget. The conditions
    before the cut are well-formed and are kept.
    """
    global TRUNCATED, REJECTED
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        # The answer stops mid-object, which is the output budget.
        TRUNCATED += 1
    else:
        try:
            return _validate(payload, words, model)
        except ValidationError:
            # A complete answer the contract refuses. Counted apart from
            # truncation, because tightening a field used to show up as a
            # truncation and the two call for opposite fixes: a bigger budget
            # against a narrower grammar.
            REJECTED += 1
    out = []
    for obj in _objects(raw):
        try:
            out += _validate({"conditions": [obj]}, words, model)
        except ValidationError:
            continue
    return out


def _ungroup(conds: list) -> list:
    """`Group` is the grammar's disjunction; `AnyOf` is the contract's.

    Converted at the boundary, so the guard chain and `AllOf` see one shape. A
    group of one member is unwrapped: the 8B answered single conditions that
    way, and a one-member disjunction is the surrounding conjunction anyway.
    """
    out = []
    for c in conds:
        if not isinstance(c, Group):
            out.append(c)
        elif len(c.of) == 1:
            out.append(c.of[0])
        elif c.of:
            out.append(AnyOf(of=list(c.of)))
    return out


def _validate(payload: dict, words: list[str] | None, model: type | None = None) -> list:
    if model is not None:
        return _ungroup(model.model_validate(payload).conditions)
    if POINT:
        pointed = Pointed.model_validate(payload).conditions
        return [LEAF.validate_python(_slice(words or [], c)) for c in pointed]
    return _ungroup(Extracted.model_validate(payload).conditions)


def _ask(units: list[str]) -> list[list]:
    """One constrained call per unit, conditions back in the same order."""
    if not units:
        return []
    shown = [number(u) if POINT else u for u in units]
    if BACKEND == "pydantic_ai":
        from . import agent as pai

        global FAILED
        got = pai.extract(shown, SYSTEM, Extracted, MODEL, BASE_URL, OUT,
                          workers=WORKERS)
        for u, (_, raw, usage) in zip(units, got, strict=True):
            _record({"pass": "clause", "unit": u, "answer": raw, "usage": usage})
        FAILED += sum(1 for o, _, _ in got if o is None)
        return [list(o.conditions) if o else [] for o, _, _ in got]
    convs = [[{"role": "system", "content": SYSTEM}, {"role": "user", "content": s}] for s in shown]
    raw = remote.generate(convs, BASE_URL, MODEL, SCHEMA, OUT, workers=WORKERS)
    for u, t in zip(units, raw, strict=True):
        _record({"pass": "clause", "unit": u, "answer": t})
    return [_conditions(t, u.split()) for t, u in zip(raw, units, strict=True)]


def _dx(segs: list[str]) -> list:
    """The disease, once per block, as the only thing that call is asked for.

    Asking per clause lost 19 of 27 annotated diagnoses in the 70B run: shown a
    sentence carrying both an age band and a disease, it returned the age. The
    disease is a property of the block, so this is also the pass that can see a
    bare indication title for what it is.
    """
    # ponytail: copies the span rather than pointing, so POINT does not reach
    # this pass. Extend `_pointing` over Diagnosis if a pointed run needs it.
    text = "\n".join(segs).strip()
    if not DX_BLOCK or not text:
        return []
    if BACKEND == "pydantic_ai":
        from . import agent as pai

        global FAILED
        (out, raw, usage), = pai.extract([text], _DX_SYSTEM, DxExtracted,
                                         MODEL, BASE_URL, OUT)
        _record({"pass": "diagnosis", "unit": text, "answer": raw, "usage": usage})
        FAILED += out is None
        return list(out.conditions) if out else []
    convs = [[{"role": "system", "content": _DX_SYSTEM}, {"role": "user", "content": text}]]
    raw = remote.generate(convs, BASE_URL, MODEL, DX_SCHEMA, OUT)
    _record({"pass": "diagnosis", "unit": text, "answer": raw[0]})
    return _conditions(raw[0], model=DxExtracted)


def _flat(answers: list[list], extra: list | None = None):
    out = one_prescriber(
        named_therapy(graded(dedupe(negate(split_partners((extra or []) + [c for a in answers for c in a])))))
    )
    return AllOf(of=out) if out else None


def _entry(segs: list[str]):
    """Extract per clause, and take the tree from the text rather than the model.

    The structure parser has already read the layout: a heading introducing a
    list, its items, and whether the introduction says they are cumulative or
    alternatives. So a disjunction becomes an AnyOf because the German says
    "einer oder mehrere", not because a model inferred it from a fragment that
    never contained the heading.
    """
    dx = _dx(segs)
    if UNIT == "block":
        # one call, the whole text, no tree to hang the answers on
        return _flat(_ask(segs), dx)
    if UNIT == "routed":
        # the router's filtering, but no splitting: everything it kept, joined
        # into one call. Isolates the two halves of the clause pipeline, which
        # change together everywhere else -- "block" is unrouted and unsplit,
        # "clause" is routed and split, and only this says which of the two
        # the recall depends on.
        return _flat(_ask(["\n".join(segs)]) if segs else [], dx)
    if UNIT == "segment":
        return _flat(_ask(segs), dx)

    tree = structure.parse(segs)
    units = structure.clauses(tree)
    answers = dict(zip(units, _ask(units), strict=True))

    # the disease holds for the whole block, so it sits beside the clauses
    out: list = list(dx)
    for node in tree:
        if isinstance(node, structure.Clause):
            out += answers.get(node.text, [])
            continue
        # the introduction's own conditions hold for every alternative, so they
        # sit beside the group rather than inside it
        out += answers.get(node.intro, []) if node.intro else []
        found = [c for child in node.children for c in answers.get(child.text, [])]
        if not found:
            continue
        # a group of one is AllOf with extra steps, and a cumulative group is
        # already what the surrounding AllOf means
        if node.connective == "any" and len(found) > 1:
            out.append(AnyOf(of=found))
        else:
            out += found

    out = one_prescriber(named_therapy(graded(dedupe(negate(split_partners(out))))))
    return AllOf(of=out) if out else None


def compile_block(block: dict) -> Limitatio:
    """The model replaces `entry` and nothing else.

    The text, the codes and the three non-predicate buckets are all routed by
    regex, so the baseline builds the shell and no model goes near the payment
    or cross-reference prose.
    """
    # ponytail: one generate call per block, so the batch is the ~3 condition
    # segments of that block and the GPU idles between blocks. Upgrade path is a
    # compile_blocks(blocks) that flattens every segment of the corpus into one
    # call, which needs build.compile_all to hand over all blocks at once.
    lim = baseline.compile_block(block)
    segs = segment.split_routed(block.get("description") or "").get("condition", [])
    return lim.model_copy(update={"entry": _entry(segs), "compiler": NAME})
