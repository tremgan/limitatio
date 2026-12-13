"""Apertus compiler: the same seam as the baseline, with a model behind it.

Runs offline in the compile image, never at request time. One guided-decoding
call per condition-routed segment, constrained to the condition schema, so the model
cannot name a condition kind that does not exist and cannot emit malformed
JSON. Apertus is the choice because the weights, the training data and the
licence are all nameable, which is what makes a compiled predicate defensible,
and because the texts are German and French.

Spans are not checked here. `build.compile_all` runs `spans.verify` and drops
the whole predicate when a span is not verbatim in the source, which is the
quality signal the rejection count reports. Repairing it here would hide that.
"""

import functools
import json
import os
import pathlib
import re
import tomllib
from functools import reduce
from operator import or_
from typing import Annotated, Literal, get_args

from limitatio_core.schema import AllOf, AnyCondition, AnyOf, Limitatio
from pydantic import BaseModel, Field, TypeAdapter, ValidationError, create_model
from pydantic_core import PydanticUndefined

from .. import segment, structure
from . import baseline, dedupe, negate, split_partners

RUNS = pathlib.Path(os.environ.get("LIMITATIO_EXPERIMENTS", "experiments.toml"))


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


MODEL = str(_opt("model", "swiss-ai/Apertus-8B-Instruct-2509"))
# The one per-experiment thing that would otherwise be baked into the image.
# Point `prompt` at a file to try a variant without rebuilding; the prompt's
# hash lands in the predictions file and in the MLflow run either way.
PROMPT = _opt("prompt") or None
# A 70B in bf16 does not fit one GPU, so switching to one means splitting it
# across however many the job was allocated. 1 is correct for the 8B.
TP = int(_opt("tp", 1))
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
# loses its tail, so the budget has to be set per unit. `ctx` only has to hold
# the prompt plus `out`: the longest block is ~2700 tokens.
OUT = int(_opt("out", 2048))
CTX = int(_opt("ctx", 8192))
# Apertus-8B in bf16 is ~16.1 GB and the student cluster caps a job at one
# 15.9 GB card, so the weights have to be quantized to run there at all. fp8 is
# native on Blackwell and halves them. It changes the numerics, so it is part of
# the run's identity, not a detail: it lands in NAME and in the MLflow params.
QUANT = _opt("quant") or None
NAME = f"llm:{MODEL}" + (f"+{QUANT}" if QUANT else "")


Leaf = Annotated[AnyCondition, Field(discriminator="kind")]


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
    reduce(or_, (_pointing(m) for m in get_args(AnyCondition))), Field(discriminator="kind")
]


class Pointed(BaseModel):
    """Word indices, so the span is sliced rather than transcribed. The grammar
    bounds them, so an index outside the segment is unrepresentable."""

    conditions: list[PointedLeaf] = []


SCHEMA = Pointed.model_json_schema() if POINT else Extracted.model_json_schema()
LEAF = TypeAdapter(Annotated[AnyCondition, Field(discriminator="kind")])


def number(seg: str) -> str:
    """"[0]In [1]Kombination ..." -- the index sits next to the word, so the
    model reads it instead of counting to it, which it cannot do."""
    return " ".join(f"[{i}]{w}" for i, w in enumerate(seg.split()))

_DEFAULT_SYSTEM = """You extract coverage conditions from one sentence of the Swiss \
Spezialitätenliste (German or French) and return JSON.

The condition kinds, and the only thing each may mean:
- diagnosis: the disease the drug is reimbursed for. The value must name the \
disease itself, with its noun. Words describing a stage or a course -- \
rezidivierend, refraktär, metastasiert, fortgeschritten, schwer, \
therapieresistent -- belong to that one diagnosis and are never a diagnosis \
on their own: "rezidivierendem und/oder refraktärem Multiplem Myelom" is \
one diagnosis of "multiples Myelom", not two of "rezidivierend" and \
"refraktär".
- age: "Erwachsenen" is min_years 18; "Kindern ab N Jahren" is min_years N.
- severity: a stated disease stage or grade.
- line_of_therapy: "Erstlinien..." is min_line 1 and max_line 1; "ab zweiter \
Therapielinie" or "2L+" is min_line 2 with no max.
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
text says. A group holds conditions, never another group. An "oder" between \
two adjectives in front of one noun is not a choice between conditions: it \
describes one thing, and splitting it loses the noun that named it.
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
{"kind": "line_of_therapy", "span": "Erstlinienbehandlung", "min_line": 1, "max_line": 1},
{"kind": "age", "span": "Erwachsenen", "min_years": 18},
{"kind": "risk_profile", "span": "intermediärem/ungünstigem Risikoprofil", "any_of": ["intermediär", "ungünstig"]},
{"kind": "dose_ceiling", "span": "maximale Dosierung von CABOMETYX beträgt 40 mg täglich", "mg": 40, "per": "day", "per_n": 1}
]}"""


_POINT_RULES = """
The input is numbered word by word. Instead of copying the text of a condition,
give "start" and "end": the index of its first and last word, both inclusive.

Example input:
[0]In [1]Kombination [2]mit [3]Nivolumab [4]fuer [5]die [6]Erstlinienbehandlung \
[7]bei [8]Erwachsenen

Example output:
{"conditions": [
{"kind": "combination_partner", "start": 0, "end": 3, "partner": "Nivolumab"},
{"kind": "line_of_therapy", "start": 6, "end": 6, "min_line": 1, "max_line": 1},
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


def _slice(words: list[str], c) -> dict:
    """Word indices back to a span. `segment.plain` collapses whitespace, so
    joining with single spaces reproduces the source exactly."""
    lo = max(0, min(c.start, len(words) - 1))
    hi = max(lo, min(c.end, len(words) - 1))
    d = c.model_dump()
    d.pop("start"), d.pop("end")
    return d | {"span": " ".join(words[lo : hi + 1])}


@functools.cache
def _engine():
    from vllm import LLM

    return LLM(model=MODEL, seed=0, max_model_len=CTX, tensor_parallel_size=TP,
               quantization=QUANT, gpu_memory_utilization=0.92)


@functools.cache
def _params():
    # The constraint is applied to the logits by xgrammar, so it does not depend
    # on Apertus having been trained for tool use. `guided_json` is the
    # deprecated spelling of this.
    from vllm import SamplingParams
    from vllm.sampling_params import StructuredOutputsParams

    return SamplingParams(
        temperature=0,
        seed=0,
        max_tokens=OUT,
        structured_outputs=StructuredOutputsParams(json=SCHEMA),
    )


#: Answers that only parsed because the tail was dropped. Truncation is a
#: quality signal, not a detail, so it is counted and reported rather than
#: absorbed silently by the salvage below.
TRUNCATED = 0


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


def _conditions(raw: str, words: list[str] | None = None) -> list:
    """One model answer to conditions.

    A truncated generation is the one way guided decoding still yields
    unparseable text. Validating the whole answer then fails, which used to
    drop the block entirely -- 17 of 50 in the block control, every one of them
    a block whose conditions did not fit the output budget. The conditions
    before the cut are well-formed and are kept.
    """
    global TRUNCATED
    try:
        return _validate(json.loads(raw), words)
    except (ValidationError, json.JSONDecodeError):
        pass
    TRUNCATED += 1
    out = []
    for obj in _objects(raw):
        try:
            out += _validate({"conditions": [obj]}, words)
        except ValidationError:
            continue
    return out


def _validate(payload: dict, words: list[str] | None) -> list:
    if POINT:
        pointed = Pointed.model_validate(payload).conditions
        return [LEAF.validate_python(_slice(words or [], c)) for c in pointed]
    return Extracted.model_validate(payload).conditions


def _ask(units: list[str]) -> list[list]:
    """One constrained call per unit, conditions back in the same order."""
    if not units:
        return []
    shown = [number(u) if POINT else u for u in units]
    convs = [[{"role": "system", "content": SYSTEM}, {"role": "user", "content": s}] for s in shown]
    outs = _engine().chat(convs, _params())
    return [_conditions(o.outputs[0].text, u.split()) for o, u in zip(outs, units, strict=True)]


def _flat(answers: list[list]):
    out = dedupe(negate(split_partners([c for a in answers for c in a])))
    return AllOf(of=out) if out else None


def _entry(segs: list[str]):
    """Extract per clause, and take the tree from the text rather than the model.

    The structure parser has already read the layout: a heading introducing a
    list, its items, and whether the introduction says they are cumulative or
    alternatives. So a disjunction becomes an AnyOf because the German says
    "einer oder mehrere", not because a model inferred it from a fragment that
    never contained the heading.
    """
    if UNIT == "block":
        # one call, the whole text, no tree to hang the answers on
        return _flat(_ask(segs))
    if UNIT == "segment":
        return _flat(_ask(segs))

    tree = structure.parse(segs)
    units = structure.clauses(tree)
    answers = dict(zip(units, _ask(units), strict=True))

    out: list = []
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

    out = dedupe(negate(split_partners(out)))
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
    return lim.model_copy(update={"entry": _entry(segs)})
