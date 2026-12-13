"""The LLM compiler's parse path, with no GPU and no vllm installed.

Everything vLLM touches is behind a lazy import, so the only thing worth
testing off-cluster is the schema the model is constrained to and what happens
to its answer. The span check itself lives in build.compile_all.
"""

import json
import sys

from limitatio_compile.compiler import llm


def test_importing_the_compiler_loads_no_model_library():
    assert "vllm" not in sys.modules and "torch" not in sys.modules


def test_the_constrained_schema_is_not_recursive():
    """A nested Node would put a cyclic $ref in the schema, which xgrammar
    cannot compile. Fails here instead of on a GPU node."""
    assert "AllOf" not in json.dumps(llm.SCHEMA)
    assert "AnyOf" not in json.dumps(llm.SCHEMA)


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
