"""The LLM compiler's parse path, with no GPU and no vllm installed.

Everything vLLM touches is behind a lazy import, so the only thing worth
testing off-cluster is the schema the model is constrained to and what happens
to its answer. The span check itself lives in main.compile_all.
"""

import json
import sys

from limitatio_compile.compiler import llm


def test_importing_the_compiler_loads_no_model_library():
    assert "vllm" not in sys.modules and "torch" not in sys.modules


def _refs(node) -> list[str]:
    if isinstance(node, dict):
        return ([node["$ref"]] if "$ref" in node else []) + [
            r for v in node.values() for r in _refs(v)
        ]
    if isinstance(node, list):
        return [r for v in node for r in _refs(v)]
    return []


def test_the_constrained_schema_is_not_recursive():
    """A nested Node would put a cyclic $ref in the schema, which xgrammar
    cannot compile. Fails here instead of on a GPU node.

    Asserted over the definitions and the references, not over the serialised
    text: the substring test this replaced matched the word `AllOf` inside a
    docstring, which pydantic copies into `description`.
    """
    defs = llm.SCHEMA["$defs"]
    assert not {"AllOf", "AnyOf", "Group", "Node"} & set(defs), "a node type reached the grammar"

    refs = {r for d in defs.values() for r in _refs(d)} | set(_refs(llm.SCHEMA))
    assert refs <= {f"#/$defs/{k}" for k in defs}, "a $ref outside $defs"
    for name, d in defs.items():
        assert f"#/$defs/{name}" not in _refs(d), f"{name} refers to itself"


def test_a_model_answer_becomes_leaf_conditions():
    raw = json.dumps(
        {
            "conditions": [
                {"kind": "age", "span": "Erwachsenen", "min_years": 18},
                {
                    "kind": "dose_ceiling",
                    "span": "maximale Dosierung von CABOMETYX beträgt 40 mg täglich",
                    "mg": 40,
                    "per": "day",
                },
            ]
        }
    )
    conditions = llm._conditions(raw)
    assert [x.kind for x in conditions] == ["age", "dose_ceiling"]
    assert conditions[1].mg == 40.0


def test_an_empty_answer_and_a_truncated_one_both_yield_nothing():
    assert llm._conditions('{"conditions": []}') == []
    assert llm._conditions('{"conditions": [{"kind": "age", "span": "Erwa') == []


def test_the_prediction_path_hands_the_model_the_whole_block(monkeypatch):
    """`predict` and `compile_block` both call `_entry`, and a list reaching it
    instead of the text fails only once the endpoint is already being paid."""
    # not the module-level `llm`: test_boundary drops every limitatio_compile
    # module from sys.modules, so `predict` may bind a freshly imported one and
    # patching the stale object silently patches nothing.
    from limitatio_compile.compiler import llm as _llm
    from limitatio_compile.eval import predict

    seen: list[str] = []
    monkeypatch.setattr(_llm, "_ask", lambda units: [seen.append(u) or [] for u in units])
    monkeypatch.setattr(_llm, "_dx", lambda units: [])

    text = "Zur Behandlung von erwachsenen Patienten."
    row = {"text_hash": "h", "trademark": "X", "indication_code": None,
           "text": text, "segments": [{"route": "condition", "text": text}]}
    assert predict._one_block(row, "llm")["pred"] == []
    assert seen == [row["text"]]


def test_the_eval_path_hands_the_model_what_production_hands_it(monkeypatch):
    """The annotated set stores segments, the deployed path has only the markup.
    Rejoining the segments has to reproduce `MARKUP.lines` exactly, or every
    number in EVAL.md is scored against a prompt production never sends."""
    from limitatio_compile.compiler import llm as _llm
    from limitatio_compile.eval import predict
    from limitatio_compile.route import DE
    from limitatio_compile.segment import MARKUP

    html = ("Zur Behandlung von erwachsenen Patienten.<br>"
            "<b>Therapiefortsetzung:</b><br>- nur bei Ansprechen nach 6 Monaten.")
    row = {"text_hash": "h", "trademark": "X", "indication_code": None,
           "text": MARKUP.plain(html),
           "segments": [{"route": r, "text": s} for s, r in DE.tagged(html)]}

    seen: list[str] = []
    monkeypatch.setattr(_llm, "_ask", lambda units: [seen.append(u) or [] for u in units])
    monkeypatch.setattr(_llm, "_dx", lambda units: [])
    predict._one_block(row, "llm")

    assert seen == [MARKUP.lines(html)]
    assert "\n" in seen[0]
