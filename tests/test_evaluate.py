"""Kleene semantics, then the property test over the live corpus."""

import pathlib

import pytest
from proviso import synth
from proviso.evaluate import evaluate, report
from proviso.schema import Age, AllOf, AnyOf, Case, CombinationPartner, DoseCeiling
from proviso_compile import baseline, pull

A = Age(span="Erwachsenen", min_years=18)
C = CombinationPartner(span="in Kombination mit Nivolumab", partner="Nivolumab")


def test_leaf_unknown_when_case_silent():
    assert evaluate(A, Case()) is None


def test_leaf_true_and_false():
    assert evaluate(A, Case(age_years=61)) is True
    assert evaluate(A, Case(age_years=12)) is False


def test_all_of_false_beats_unknown():
    node = AllOf(of=[A, C])
    assert evaluate(node, Case(age_years=12)) is False  # violated, despite silence on C
    assert evaluate(node, Case(age_years=61)) is None  # satisfied A, silent on C


def test_any_of_true_beats_unknown():
    node = AnyOf(of=[A, C])
    assert evaluate(node, Case(age_years=61)) is True
    assert evaluate(node, Case(age_years=12)) is None  # one false, one silent
    assert evaluate(node, Case(age_years=12, combination_partners=["other"])) is False


def test_dose_period_mismatch_is_unknown_not_false():
    d = DoseCeiling(span="maximal 40 mg täglich", mg=40, per="day")
    assert evaluate(d, Case(planned_dose_mg=40, planned_dose_per="month")) is None


def test_report_lists_violated_and_missing():
    r = report(AllOf(of=[A, C]), Case(age_years=12))
    assert r["verdict"] == "violated"
    assert r["violated"] == ["Erwachsenen"]
    assert r["missing"] == ["in Kombination mit Nivolumab"]


SNAP = pathlib.Path(__file__).parent.parent / "data" / "sl-2026-12.json.gz"


@pytest.mark.skipif(not SNAP.exists(), reason="no snapshot; run python -m proviso.pull")
def test_property_ablate_and_violate_every_leaf():
    """For every predicate the baseline compiles off the real corpus:
    satisfying -> True, drop one leaf's field -> None, contradict it -> False.

    This is what catches a dropped or mis-wired clause. It tests the evaluator,
    not the compiler: see the note in synth.py.
    """
    lims = [baseline.compile_block(b) for b in pull.blocks(pull.load(SNAP))]
    preds = [l.entry for l in lims if l.entry and l.entry.of and synth.satisfiable(l.entry)]
    assert len(preds) > 1000, f"only {len(preds)} testable predicates"

    for node in preds:
        assert evaluate(node, synth.satisfying(node)) is True
        for i in range(len(node.of)):
            assert evaluate(node, synth.ablated(node, i)) is None
            bad = synth.violated(node, i)
            if bad is not None:
                assert evaluate(node, bad) is False


def test_prior_therapy_matches_in_both_directions():
    """The Limitatio phrase is often longer than what a case records, and
    sometimes shorter. Found by running the Cabometyx example by hand."""
    from proviso.schema import PriorTherapy, PriorTherapyRecord

    leaf = PriorTherapy(
        span="nach vorangegangener zielgerichteter Therapie gegen VEGF",
        any_of=["zielgerichteter Therapie gegen VEGF (vaskularer endothelialer Wachstumsfaktor)"],
    )
    terse = Case(prior_therapies=[PriorTherapyRecord(name="zielgerichteter Therapie gegen VEGF")])
    assert evaluate(leaf, terse) is True
    assert evaluate(leaf, Case(prior_therapies=[PriorTherapyRecord(name="Sunitinib")])) is False
