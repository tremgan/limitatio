"""Apertus compiler: a model behind `compile_block(block) -> Limitatio`.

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

Spans are not checked here. `main.compile_all` runs `spans.verify` and drops
the whole predicate when a span is not verbatim in the source, which is the
quality signal the rejection count reports. Repairing it here would hide that.
"""

import json
import os
import pathlib
import threading
import tomllib
from functools import reduce
from operator import or_
from typing import Annotated, get_args

from limitatio_core.schema import AllOf, AnyPredicate, Diagnosis, Limitatio
from pydantic import BaseModel, Field, ValidationError

from ..route import DE
from ..segment import MARKUP
from . import remote
from .guards import chain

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
# The output budget, not the context, is what binds. One call per block has to
# emit every condition in it, and at roughly 75 tokens a condition the 512 that
# was ample per clause truncated the generation for every block over ~1500
# characters. The prefix before the cut is salvaged, but a block whose
# conditions do not fit still loses its tail.
OUT = int(_opt("out", 2048))
# Which client puts the request on the wire. "remote" is the hand-rolled
# OpenAI call; "pydantic_ai" validates inside the agent and forces a named tool
# call, which is the only shape this endpoint actually honours. Kept selectable
# so the two can be scored against each other rather than swapped on faith.
BACKEND = str(_opt("backend", "remote"))
# The two concurrency knobs live together because only their product matters:
# it is what the endpoint sees at once, and 429s start well before 64. BLOCKS
# is the one worth widening -- one call per block has nothing to overlap within
# it, which is why 100 serial round-trips took 19 minutes against the clause
# runs' 3.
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


class Extracted(BaseModel):
    """What the model is allowed to say about one segment.

    A flat list, not the full `Node`: Python wraps it in `AllOf`, because a
    recursive schema makes a cyclic $ref that constrained decoding handles
    badly. A one-level `Group` was tried twice and reverted both times -- the
    8B wrapped single conditions in one-member groups and the 70B emitted 48
    groups against 3, costing 10 precision points and doubling the bad-span
    rate. A disjunction inside one sentence therefore has no expression; see
    `decisions.md` 10.
    """

    conditions: list[Leaf] = []


class DxExtracted(BaseModel):
    """The diagnosis pass's whole answer. One kind, so the grammar cannot let it
    wander into the fields the clause pass is responsible for."""

    conditions: list[Diagnosis] = []


SCHEMA = Extracted.model_json_schema()
DX_SCHEMA = DxExtracted.model_json_schema()


_DEFAULT_SYSTEM = """You extract coverage conditions from the reimbursement text \
of one drug from the Swiss Spezialitätenliste (German or French) and return JSON.

The text is a whole block: several sentences, one per line, in the order the \
authority wrote them. A line may be a heading for the lines under it.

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
Versagen or Progression, "intolerant" for Unverträglichkeit, "either" if unsaid. \
When the clause bounds how recent the therapy was -- "innerhalb der letzten 6 \
Monate", "in den vorangegangenen 12 Monaten" -- add within_months with that \
number. Without it the clause means the patient never had the therapy at all, \
which is a different claim.
- combination_partner: a drug this one must be given with.
- monotherapy: the drug must be given alone, with no partner at all -- "als \
Monotherapie", "kein weiteres systemisches Arzneimittel". It has no fields. Use \
negated true for "nur in Kombination", which requires a partner without naming one.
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
3. One condition per distinct claim. Do not restate a claim you have already \
made anywhere in this text, and give the disease one diagnosis, not one per criterion.
4. A line that states no condition a patient can meet contributes nothing. \
Headings, indication titles, markers like "(mit Preismodell)", price and \
reporting mechanics, documentation and registry duties, and rules about \
stopping or continuing the therapy are all of that sort. Return \
{"conditions": []} only when the whole text is.
5. Extract only what is written. Nothing implied, nothing from medical knowledge.
6. Set "negated": true when the text forbids the condition rather than \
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


SYSTEM = pathlib.Path(PROMPT).read_text() if PROMPT else _DEFAULT_SYSTEM
if DX_BLOCK:
    # `_dx` asks for the disease once per block, so it must stop competing with
    # the obligations here. The grammar already forbids it; saying so as well
    # keeps the prompt from describing a kind the answer cannot contain.
    SYSTEM = SYSTEM.replace("- diagnosis: the disease the drug is reimbursed for.\n", "")
    SYSTEM = SYSTEM.replace(", and give the disease one diagnosis, not one per criterion", "")
    SYSTEM += ('\n\nDo not name the disease. It is extracted separately, and "diagnosis"'
               " is not one of the kinds above.")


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


def _conditions(raw: str, model: type | None = None) -> list:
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
            return _validate(payload, model)
        except ValidationError:
            # A complete answer the contract refuses. Counted apart from
            # truncation, because tightening a field used to show up as a
            # truncation and the two call for opposite fixes: a bigger budget
            # against a narrower grammar.
            REJECTED += 1
    out = []
    for obj in _objects(raw):
        try:
            out += _validate({"conditions": [obj]}, model)
        except ValidationError:
            continue
    return out


def _validate(payload: dict, model: type | None = None) -> list:
    return list((model or Extracted).model_validate(payload).conditions)


def _ask(units: list[str]) -> list[list]:
    """One constrained call per unit, conditions back in the same order."""
    if not units:
        return []
    if BACKEND == "pydantic_ai":
        from . import agent as pai

        global FAILED
        got = pai.extract(units, SYSTEM, Extracted, MODEL, BASE_URL, OUT,
                          workers=WORKERS)
        for u, (_, raw, usage) in zip(units, got, strict=True):
            _record({"pass": "clause", "unit": u, "answer": raw, "usage": usage})
        FAILED += sum(1 for o, _, _ in got if o is None)
        return [list(o.conditions) if o else [] for o, _, _ in got]
    convs = [[{"role": "system", "content": SYSTEM}, {"role": "user", "content": u}] for u in units]
    raw = remote.generate(convs, BASE_URL, MODEL, SCHEMA, OUT, workers=WORKERS)
    for u, t in zip(units, raw, strict=True):
        _record({"pass": "clause", "unit": u, "answer": t})
    return [_conditions(t) for t in raw]


def _dx(segs: list[str]) -> list:
    """The disease, once per block, as the only thing that call is asked for.

    Asking per clause lost 19 of 27 annotated diagnoses in the 70B run: shown a
    sentence carrying both an age band and a disease, it returned the age. The
    disease is a property of the block, so this is also the pass that can see a
    bare indication title for what it is.
    """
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
    out = chain((extra or []) + [c for a in answers for c in a])
    return AllOf(of=out) if out else None


def _entry(text: str):
    """One call, the block's prose as written.

    There is no routing and no structure parser in front of this any more. The
    router decided which sentences the model was allowed to see, by matching a
    German cue anywhere in a <br>-delimited segment and filing the whole
    segment under it, so an indication sitting beside a stopping rule went to
    `obligation` and the model was never shown it: 756 condition sentences
    across 426 of 1,600 texts. Every fix was another cue, and the cue list was
    the thing deciding what the compiler could possibly find.

    The structure parser went with it. It read a bulleted list's heading to
    decide whether the items were cumulative or alternatives, which is a real
    reading of the layout, but it only ever applied to lists carrying an
    explicit introduction and it bought that at the cost of being the only
    thing that could produce an `AnyOf`.

    So the model is handed the block and says what it finds. What it may say is
    still the grammar's business, and the span check still rejects anything it
    did not copy.
    """
    if not text.strip():
        return None
    dx = _dx([text])
    return _flat(_ask([text]), dx)


def compile_block(block: dict) -> Limitatio:
    """The model replaces `entry` and nothing else.

    `route.record` fills the rest -- text, codes, obligations, payment,
    cross-references -- by routing the markup. The model is not filtered by
    that routing: it is handed the whole block, breaks and all.
    """
    html = block.get("description") or ""
    return DE.record(block).model_copy(
        update={"entry": _entry(MARKUP.lines(html)), "compiler": NAME}
    )
