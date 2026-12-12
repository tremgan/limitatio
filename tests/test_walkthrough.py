"""End-to-end on the real snapshot: the hand-written case from the note.

Unlike the synthesised cases, this one was written from the prose, so it does
test the compiler and not just the evaluator.
"""

import json
import pathlib

import pytest
from proviso.evaluate import report
from proviso.schema import Case
from proviso_compile import baseline, pull

ROOT = pathlib.Path(__file__).parent.parent
SNAP = ROOT / "data" / "sl-2026-12.json.gz"
FIX = ROOT / "eval" / "cases" / "cabometyx_post_io.json"

pytestmark = pytest.mark.skipif(not SNAP.exists(), reason="no snapshot")


def _predicates(trademark):
    out = {}
    for b in pull.blocks(pull.load(SNAP)):
        if b["trademark"] != trademark:
            continue
        lim = baseline.compile_block(b)
        if lim.indication_code and lim.entry and lim.entry.of:
            out[lim.indication_code] = lim
    return out


def test_patient_fails_both_cabometyx_indications():
    fix = json.loads(FIX.read_text())
    case = Case(**fix["case"])
    preds = _predicates(fix["trademark"])

    for code, expected in fix["expected"].items():
        assert code in preds, f"{code} not compiled"
        assert report(preds[code].entry, case)["verdict"] == expected, code


def test_the_failing_clause_is_the_prior_vegf_therapy():
    fix = json.loads(FIX.read_text())
    r = report(_predicates("Cabometyx")["20708.01"].entry, Case(**fix["case"]))
    assert any("VEGF" in s for s in r["violated"]), r


def test_general_block_carries_the_cost_approval_requirement():
    """Conditions compose: the 20708.XX header holds the cost-approval duty
    that the per-indication blocks do not repeat."""
    lims = {}
    for b in pull.blocks(pull.load(SNAP)):
        if b["trademark"] == "Cabometyx" and b["indication_code"]:
            lims[b["indication_code"]] = baseline.compile_block(b)
    assert lims["20708.XX"].requires_cost_approval
    assert not lims["20708.01"].requires_cost_approval
