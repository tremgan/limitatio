"""The diagnosis pass, which is a grammar change as much as a prompt change.

`DX_BLOCK` is read at import, so each case runs in its own interpreter: setting
the environment after `llm` is imported would change nothing. What is worth
pinning is that the clause pass cannot emit a diagnosis at all when the
separate pass is responsible for it -- an instruction can be ignored, an absent
grammar branch cannot -- and that the default run is untouched.
"""

import json
import os
import subprocess
import sys

CODE = (
    "import json;"
    "from limitatio_compile.compiler import llm;"
    "print(json.dumps({"
    "'dx_block': llm.DX_BLOCK,"
    "'clause_kinds': sorted(llm.SCHEMA['$defs'].keys()),"
    "'dx_kinds': sorted(llm.DX_SCHEMA['$defs'].keys()),"
    "'prompt_names_diagnosis': 'diagnosis:' in llm.SYSTEM,"
    "}))"
)


def resolved(run: str) -> dict:
    out = subprocess.run([sys.executable, "-c", CODE], check=False, text=True,
                         capture_output=True, env={**os.environ, "LIMITATIO_RUN": run})
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_the_clause_pass_cannot_emit_a_diagnosis_in_the_dx_run():
    r = resolved("dx")
    assert r["dx_block"] is True
    assert not [k for k in r["clause_kinds"] if "Diagnosis" in k], r["clause_kinds"]
    assert r["clause_kinds"], "the other nine kinds must survive the narrowing"
    assert not r["prompt_names_diagnosis"], "the prompt still describes a kind it cannot emit"


def test_the_diagnosis_pass_asks_for_nothing_else():
    r = resolved("dx")
    assert r["dx_kinds"] == ["Diagnosis"], r["dx_kinds"]


def test_the_default_run_carries_the_disease():
    """The flag is off by default, so the default run must still carry the
    disease. It is what every bare `limitatio-predict` and every test that
    imports `llm` resolves to, so narrowing it is never a quiet change."""
    r = resolved("plain")
    assert r["dx_block"] is False
    assert [k for k in r["clause_kinds"] if "Diagnosis" in k]
    assert r["prompt_names_diagnosis"]


def test_a_diagnosis_answer_parses_through_the_shared_salvage():
    from limitatio_compile.compiler import llm

    raw = json.dumps({"conditions": [
        {"kind": "diagnosis", "span": "Herpes zoster", "any_of": ["Herpes zoster"]}]})
    got = llm._conditions(raw, model=llm.DxExtracted)
    assert [c.kind for c in got] == ["diagnosis"]
    assert got[0].any_of == ["Herpes zoster"]


def test_a_truncated_diagnosis_answer_keeps_the_prefix():
    from limitatio_compile.compiler import llm

    cut = '{"conditions": [{"kind": "diagnosis", "span": "Kolorektalkarzinom", ' \
          '"any_of": ["Kolorektalkarzinom"]}, {"kind": "diagn'
    got = llm._conditions(cut, model=llm.DxExtracted)
    assert [c.span for c in got] == ["Kolorektalkarzinom"]
