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
