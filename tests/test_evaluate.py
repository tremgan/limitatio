"""Kleene semantics, then the property test over the live corpus."""


import synth
from limitatio_core.evaluate import evaluate, report
from limitatio_core.schema import Age, AllOf, AnyOf, Case, CombinationPartner, DoseCeiling, branches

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


def test_doses_compare_as_a_rate_across_periods():
    """40 mg a month is 1.3 mg a day, which is inside a 40 mg daily ceiling.
    Reporting that as unknown was a gap, not a guarantee."""
    d = DoseCeiling(span="maximal 40 mg täglich", mg=40, per="day")
    assert evaluate(d, Case(planned_dose_mg=40, planned_dose_per="month")) is True
    assert evaluate(d, Case(planned_dose_mg=400, planned_dose_per="week")) is False


def test_an_interval_ceiling_is_a_rate_not_a_unit():
    """"240 mg alle zwei Wochen" had no representation before per_n: the nearest
    expressible value was simply wrong."""
    d = DoseCeiling(span="240 mg Vial alle 2 Wochen", mg=240, per="week", per_n=2)
    assert evaluate(d, Case(planned_dose_mg=240, planned_dose_per="week", planned_dose_per_n=2)) is True
    assert evaluate(d, Case(planned_dose_mg=480, planned_dose_per="week", planned_dose_per_n=2)) is False
    # same rate stated weekly
    assert evaluate(d, Case(planned_dose_mg=120, planned_dose_per="week")) is True


def test_a_per_administration_ceiling_is_not_comparable_to_a_rate():
    """"administration" has no duration, so it stays unknown rather than guessing."""
    d = DoseCeiling(span="maximal 350 mg pro Verabreichung", mg=350, per="administration")
    assert evaluate(d, Case(planned_dose_mg=350, planned_dose_per="day")) is None


def test_a_lab_threshold_reads_the_case_values():
    from limitatio_core.schema import LabValue

    lv = LabValue(span="Thrombozytenzahl < 150", analyte="Thrombozytenzahl", op="<", value=150)
    assert evaluate(lv, Case(lab_values={"Thrombozytenzahl": 90})) is True
    assert evaluate(lv, Case(lab_values={"Thrombozytenzahl": 300})) is False
    assert evaluate(lv, Case()) is None
    # named lab values that do not include this analyte stay unknown
    assert evaluate(lv, Case(lab_values={"LDH": 400})) is None


def test_report_lists_violated_and_missing():
    r = report(AllOf(of=[A, C]), Case(age_years=12))
    assert r["verdict"] == "violated"
    assert r["violated"] == [{"span": "Erwachsenen", "kind": "age"}]
    assert r["missing"] == [{"span": "in Kombination mit Nivolumab",
                             "kind": "combination_partner"}]


def test_property_ablate_and_violate_every_leaf(compiled):
    """For every predicate the rules compile off the real corpus:
    satisfying -> True, drop one condition's field -> None, contradict it -> False.

    This is what catches a dropped or mis-wired clause. It tests the evaluator,
    not the compiler: see the note in synth.py.
    """
    lims, _ = compiled
    cases = [(x.entry, b) for x in lims if x.entry and x.entry.of
             for b in branches(x.entry) if b and synth.satisfiable(b)]
    assert len(cases) > 20, f"only {len(cases)} testable branches"

    for node, branch in cases:
        alone = len(branches(node)) == 1
        assert evaluate(node, synth.satisfying(branch)) is True
        for i in range(len(branch)):
            # With one branch the verdict is exactly unknown. With several, the
            # case satisfies one branch and says nothing about the others, so
            # ablating inside it leaves the node unknown and violating leaves it
            # unknown too -- another route might still carry the patient, which
            # is what the disjunction means. Either way it must stop being True.
            got = evaluate(node, synth.ablated(branch, i))
            assert got is None if alone else got is not True
            bad = synth.violated(branch, i)
            if bad is not None:
                got = evaluate(node, bad)
                assert got is False if alone else got is not True


def test_prior_therapy_matches_in_both_directions():
    """The Limitatio phrase is often longer than what a case records, and
    sometimes shorter. Found by running the Cabometyx example by hand."""
    from limitatio_core.schema import PriorTherapy, PriorTherapyRecord

    cond = PriorTherapy(
        span="nach vorangegangener zielgerichteter Therapie gegen VEGF",
        any_of=["zielgerichteter Therapie gegen VEGF (vaskularer endothelialer Wachstumsfaktor)"],
    )
    terse = Case(prior_therapies=[PriorTherapyRecord(name="zielgerichteter Therapie gegen VEGF")])
    assert evaluate(cond, terse) is True


def test_the_vocabulary_connects_a_drug_to_the_class_the_text_names():
    """"Cabozantinib" and "zielgerichtete Therapie gegen VEGF" share no
    characters, so no string rule can connect them and the lexical evaluator
    refused a true request. The class entry resolves both sides to codes and
    L01EX07 is inside it, which is the point of carrying ATC rather than text.

    The drug is one the tracked sample carries, so this holds in CI: `data/` is
    gitignored and an index built there exists on one machine only."""
    from limitatio_core.schema import PriorTherapy, PriorTherapyRecord

    cond = PriorTherapy(
        span="nach vorangegangener zielgerichteter Therapie gegen VEGF",
        any_of=["zielgerichteter Therapie gegen VEGF (vaskularer endothelialer Wachstumsfaktor)"],
    )
    assert evaluate(cond, Case(prior_therapies=[PriorTherapyRecord(name="Cabozantinib")])) is True
    outside = Case(prior_therapies=[PriorTherapyRecord(name="Prednison")])
    assert evaluate(cond, outside) is False, "a drug outside the class is not a match"


def test_a_negated_condition_inverts_but_keeps_unknown_unknown():
    """Kleene: not-true is false, not-false is true, not-unknown is unknown.

    The third case is the one that matters. "Keine vorherige Behandlung mit X"
    against a request that never mentions prior therapies must report as a
    missing fact, not pass by default.
    """
    from limitatio_core.schema import PriorTherapy, PriorTherapyRecord

    forbidden = PriorTherapy(
        span="Keine vorherige systemische Behandlung", any_of=["Osimertinib"], negated=True
    )
    had_it = Case(prior_therapies=[PriorTherapyRecord(name="Osimertinib")])
    had_none = Case(prior_therapies=[])

    assert evaluate(forbidden, had_it) is False
    assert evaluate(forbidden, had_none) is True
    assert evaluate(forbidden, Case()) is None
    assert report(forbidden, Case())["missing"] == [
        {"span": "Keine vorherige systemische Behandlung", "kind": "prior_therapy"}]
    assert report(forbidden, had_it)["verdict"] == "violated"


def test_a_negated_concept_cannot_be_satisfied_by_a_lexical_miss():
    """The dangerous direction. A case naming a drug the vocabulary cannot place
    inside the forbidden class must not read as satisfied just because the two
    strings share no characters. Only an explicitly empty list proves absence.

    The concept here is deliberately one no vocabulary resolves: once
    "Checkpoint-Inhibitoren" against pembrolizumab became decidable through ATC
    this test needed a pair that is still open, because that is the case the
    guard exists for."""
    from limitatio_core.schema import PriorTherapy, PriorTherapyRecord

    forbidden = PriorTherapy(
        span="Ohne vorgängige Therapie mit einem Hedgehog-Signalweg-Inhibitor",
        any_of=["Hedgehog-Signalweg-Inhibitor"],
        negated=True,
    )
    unresolvable = Case(prior_therapies=[PriorTherapyRecord(name="Vismodegib")])

    assert evaluate(forbidden, unresolvable) is None
    assert report(forbidden, unresolvable)["missing"] == [
        {"span": forbidden.span, "kind": "prior_therapy"}]
    assert evaluate(forbidden, Case(prior_therapies=[])) is True
    assert evaluate(forbidden, Case(prior_therapies=[PriorTherapyRecord(name="Hedgehog-Signalweg-Inhibitor")])) is False


def test_a_negated_class_the_vocabulary_resolves_is_decided_not_abstained():
    """The other half of the same guard: when ATC *can* place the drug inside
    the forbidden class, abstaining would be the wrong answer. Prednison is
    H02AB07 and Glukokortikoide is H02AB, so the exclusion fires."""
    from limitatio_core.schema import PriorTherapy, PriorTherapyRecord

    forbidden = PriorTherapy(
        span="Ohne vorgängige Therapie mit Glukokortikoiden",
        any_of=["Glukokortikoiden"],
        negated=True,
    )
    had_one = Case(prior_therapies=[PriorTherapyRecord(name="Prednison")])
    assert evaluate(forbidden, had_one) is False
    assert report(forbidden, had_one)["violated"] == [
        {"span": forbidden.span, "kind": "prior_therapy"}]


def test_a_negated_scalar_still_decides_because_the_comparison_settles_it():
    """No concept linking is involved in a number, so negation stays two-valued."""
    from limitatio_core.schema import Age

    too_old = Age(span="nicht über 75 Jahren", min_years=75, negated=True)
    assert evaluate(too_old, Case(age_years=80)) is False
    assert evaluate(too_old, Case(age_years=60)) is True
    assert evaluate(too_old, Case()) is None


def test_two_routes_to_coverage_are_alternatives_not_a_contradiction():
    """24 of the 50 annotated blocks state more than one independent route to
    coverage, and a flat `AllOf` reads them as one impossible patient. The
    contract has carried `AnyOf` all along with nothing able to produce one, so
    this pins what a routed predicate must do before a compiler emits any.

    The last case is the one that matters: a disjunction is satisfied by one
    member, so the risk of making it producible is a silent approval.
    """
    from limitatio_core.evaluate import contradictions
    from limitatio_core.schema import AnyOf, Diagnosis

    child = AllOf(of=[Age(span="Kindern ab 2 Jahren", min_years=2, max_years=17),
                      Diagnosis(span="Morbus Pompe", any_of=["Morbus Pompe"])])
    adult = AllOf(of=[Age(span="Erwachsenen", min_years=18),
                      Diagnosis(span="Morbus Pompe", any_of=["Morbus Pompe"])])
    routed = AnyOf(of=[child, adult])

    assert len(branches(routed)) == 2
    # Flattened, the two age bands cross and the block refuses everybody.
    assert contradictions(AllOf(of=[*child.of, *adult.of]))
    assert contradictions(routed) == []

    assert evaluate(routed, Case(age_years=5, diagnosis=["Morbus Pompe"])) is True
    assert evaluate(routed, Case(age_years=40, diagnosis=["Morbus Pompe"])) is True
    assert evaluate(routed, Case(age_years=17)) is None, "silent on the disease"
    assert evaluate(routed, Case(age_years=40, diagnosis=["Diabetes"])) is False
