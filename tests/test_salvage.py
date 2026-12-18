"""A generation cut off by the output budget keeps the conditions before the cut."""

import json

from limitatio_compile.compiler import llm

WHOLE = {"conditions": [
    {"kind": "diagnosis", "any_of": ["Herpes zoster"], "span": "Herpes zoster"},
    {"kind": "age", "min_years": 18, "span": "Erwachsene"},
    {"kind": "prior_therapy", "any_of": ["Methotrexat"], "span": "nach Methotrexat"},
]}


def _cut(n: int) -> str:
    """The serialized answer cut mid-object, after `n` complete conditions."""
    s = json.dumps(WHOLE, ensure_ascii=False)
    at = [i for i, c in enumerate(s) if c == "{"][n + 1]
    return s[: at + 12]


def test_whole_answer_is_unaffected():
    got = llm._conditions(json.dumps(WHOLE))
    assert [c.kind for c in got] == ["diagnosis", "age", "prior_therapy"]


def test_truncated_answer_keeps_the_prefix():
    before = llm.TRUNCATED
    got = llm._conditions(_cut(2))
    assert [c.kind for c in got] == ["diagnosis", "age"], "the two complete ones"
    assert llm.TRUNCATED == before + 1, "and the truncation is still counted"


def test_cut_before_the_first_condition_yields_nothing():
    assert llm._conditions('{"conditions": [{"kind": "diag') == []


def test_objects_stops_at_the_closing_bracket():
    assert len(llm._objects(json.dumps(WHOLE))) == 3


def test_junk_is_not_mistaken_for_an_answer():
    assert llm._conditions("") == []
    assert llm._conditions("not json at all") == []


def test_the_audit_replays_both_passes_through_this_parser():
    """`audit` re-parses a stored answer to say which stage lost a condition, so
    it calls `_conditions` positionally. When the pointing argument was removed
    the second positional became `model`, which made every clause-pass replay
    crash on a list -- ruff cannot see it and nothing else exercises the CLI."""
    from limitatio_compile.eval import audit

    calls = [{"pass": "clause", "unit": "Bei Erwachsenen.", "answer": json.dumps(WHOLE)},
             {"pass": "diagnosis", "unit": "Herpes zoster.",
              "answer": json.dumps({"conditions": [WHOLE["conditions"][0]]})}]
    for a in calls:
        model = llm.DxExtracted if a["pass"] == "diagnosis" else None
        conds = llm._conditions(a["answer"], model=model) if model else llm._conditions(a["answer"])
        assert conds, a["pass"]
        assert audit.FINAL in audit.stages(conds)
