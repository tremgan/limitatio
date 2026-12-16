"""End to end on the sample: the hand-written case from the note.

Unlike the synthesised cases, this one was written from the prose, so it tests
the compiler and not just the evaluator.
"""

import json
import pathlib

import pytest
from limitatio_core.evaluate import report
from limitatio_core.schema import Case

FIX = pathlib.Path(__file__).parent.parent / "eval" / "cases" / "cabometyx_post_io.json"


@pytest.fixture
def predicates(compiled):
    lims, _ = compiled

    def by_code(trademark):
        return {
            x.indication_code: x
            for x in lims
            if x.trademark == trademark and x.indication_code and x.entry and x.entry.of
        }

    return by_code


def test_patient_fails_both_cabometyx_indications(predicates):
    fix = json.loads(FIX.read_text())
    case = Case(**fix["case"])
    preds = predicates(fix["trademark"])

    for code, expected in fix["expected"].items():
        assert code in preds, f"{code} not compiled"
        assert report(preds[code].entry, case)["verdict"] == expected, code


def test_the_failing_clause_is_the_prior_vegf_therapy(predicates):
    fix = json.loads(FIX.read_text())
    r = report(predicates("Cabometyx")["20708.01"].entry, Case(**fix["case"]))
    assert any("VEGF" in v["span"] for v in r["violated"]), r


def test_general_block_carries_the_cost_approval_requirement(compiled):
    """Conditions compose: the 20708.XX header holds the cost-approval duty
    that the per-indication blocks do not repeat."""
    lims, _ = compiled
    by_code = {x.indication_code: x for x in lims if x.trademark == "Cabometyx"}
    assert by_code["20708.XX"].requires_cost_approval
    assert not by_code["20708.01"].requires_cost_approval
