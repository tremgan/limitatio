"""Compile from predictions that have already been scored.

A scored run is a fact about specific output: `union-dx4` is 68.1 detection f1
because those exact conditions were compared against `eval/gold.json`. Asking
the model again produces different output, and the published numbers would then
describe something nobody is serving.

So the predictions file is the input. Blocks it names get the scored answer
and every other block gets no predicate at all, which is what `api.py` already
reads as `unknown`. `main.compile_all` verifies the spans either way, so a
prediction on disk earns the same scrutiny as a fresh compile.
"""

import json
import pathlib

from limitatio_core.schema import AllOf, Limitatio, Node
from pydantic import TypeAdapter, ValidationError

from .. import spans
from ..artifact import text_hash
from ..route import DE
from ..segment import MARKUP

_NODE = TypeAdapter(Node)

NAME = "replay"
#: text_hash -> the conditions that run predicted for it
_PRED: dict[str, list[dict]] = {}
#: blocks whose prediction carried a node this schema does not accept
DROPPED: list[str] = []
#: blocks whose prediction failed span verification, answered by the rules
FELL_BACK: list[str] = []


def use(path: pathlib.Path) -> dict:
    """Load a predictions file and become the compiler that replays it."""
    global NAME
    blob = json.loads(pathlib.Path(path).read_text())
    _PRED.clear()
    DROPPED.clear()
    FELL_BACK.clear()
    for r in blob["rows"]:
        _PRED[r["text_hash"]] = r.get("pred") or []
    NAME = blob["meta"]["name"]
    return {"name": NAME, "blocks": len(_PRED), "gold": blob["meta"].get("gold")}


def _entry(h: str) -> AllOf | None:
    """The predicted conditions, or None if the run said nothing about it.

    A node the current schema refuses is dropped and its block named, so a
    predictions file written before a schema tightening reports the loss
    instead of absorbing it.
    """
    try:
        nodes = [_NODE.validate_python(n) for n in _PRED[h]]
    except ValidationError:
        DROPPED.append(h)
        return None
    return AllOf(of=nodes) if nodes else None


def compile_block(block: dict) -> Limitatio:
    """The replayed run owns `entry`, `route.record` owns the rest.

    A predicted span that is not in the source fails `spans.verify`, and
    `main.compile_all` then drops the block whole. Dropping it serves nothing
    for that drug at all, so the block is kept with no predicate instead and
    answers `unknown`. Measured over the gold set, this is 11 texts, which used
    to keep a regex compiler's conditions and now keep none.
    """
    # The run is the provenance whether or not it produced a predicate. Left
    # blank, `load.py` reads it as "the rules" -- what blank means for an
    # artifact predating that field -- files the record under a run name
    # `serving.toml` does not list, and the drug disappears from the site. That
    # was 19 of 72 records on the first gold build.
    lim = DE.record(block).model_copy(update={"compiler": NAME})
    h = text_hash(MARKUP.plain(block.get("description") or ""))
    if h not in _PRED:
        return lim
    entry = _entry(h)
    if entry is None:
        return lim
    bad = (spans.verify(entry, lim.text) + spans.unsupported(entry) + spans.vacuous(entry))
    if bad:
        FELL_BACK.append(lim.trademark)
        return lim
    return lim.model_copy(update={"entry": entry})
