"""Compile from predictions that have already been scored.

A scored run is a fact about specific output: `union-dx4` is 68.1 detection f1
because those exact conditions were compared against `eval/gold.json`. Asking
the model again produces different output, and the published numbers would then
describe something nobody is serving.

So the predictions file is the input. Blocks it names get the scored answer and
every other block falls back to the rules. `build.compile_all` verifies the
spans of both, so a prediction on disk earns the same scrutiny as a fresh
compile.
"""

import json
import pathlib

from limitatio_core.schema import AllOf, Limitatio, Node
from pydantic import TypeAdapter, ValidationError

from .. import segment
from ..lake import text_hash
from . import baseline

_NODE = TypeAdapter(Node)

NAME = "replay"
#: text_hash -> the conditions that run predicted for it
_PRED: dict[str, list[dict]] = {}
#: blocks whose prediction carried a node this schema no longer accepts
DROPPED: list[str] = []


def use(path: pathlib.Path) -> dict:
    """Load a predictions file and become the compiler that replays it."""
    global NAME
    blob = json.loads(pathlib.Path(path).read_text())
    _PRED.clear()
    DROPPED.clear()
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
    """The replayed run owns `entry` and the rules own the rest of the shell."""
    lim = baseline.compile_block(block)
    h = text_hash(segment.plain(block.get("description") or ""))
    if h not in _PRED:
        return lim
    return lim.model_copy(update={"entry": _entry(h), "compiler": NAME})
