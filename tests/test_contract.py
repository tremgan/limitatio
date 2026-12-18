"""The contract's own guarantees, one assertion each.

Every rule here was reachable as a wrong verdict before the line it tests, and
a review that reverted each line one at a time found the suite stayed green for
all of them. They are grouped by the direction of the error, because that is the
order they matter in: a clause that approves what the prose refuses first, a
clause that refuses what the prose allows second.
"""

import pytest
from limitatio_compile.compiler.guards import named_therapy
from limitatio_core.evaluate import report
from limitatio_core.match import names, within
from limitatio_core.schema import (
    Age,
    AllOf,
    AnyOf,
    Case,
    Diagnosis,
    DoseCeiling,
    LabValue,
    PrescriberSpecialty,
    PriorTherapy,
    PriorTherapyRecord,
    RiskProfile,
    Severity,
)
from limitatio_core.vocab import severity as canon
from pydantic import ValidationError


def verdict(node, case) -> str:
    return report(node if node.kind in ("all_of", "any_of") else AllOf(of=[node]), case)["verdict"]


# --- it must not approve what the prose refuses ------------------------------


def test_a_group_with_no_members_is_unrepresentable():
    """An empty conjunction is vacuously true, so this evaluated to satisfied:
    an unconditional approval out of a compiler that extracted nothing."""
    with pytest.raises(ValidationError):
        AllOf(of=[])
    with pytest.raises(ValidationError):
        AnyOf(of=[])


def test_a_measured_row_must_name_the_analyte_not_merely_overlap_it():
    """A case recording Hb 8.2 answered an "HbA1c >= 7" clause as satisfied,
    reading a haemoglobin as a glycated fraction. A shorter key is not a looser
    spelling of a longer one."""
    hba1c = LabValue(span="HbA1c >= 7%", analyte="HbA1c", op=">=", value=7.0)
    assert verdict(hba1c, Case(lab_values={"Hb": 8.2})) == "unknown"
    assert verdict(hba1c, Case(lab_values={"HbA1c": 8.2})) == "satisfied"
    # Equal after folding, or more specific, still counts.
    assert names("NT-pro BNP", "NT-proBNP")
    assert names("HbA1c (glykiert)", "HbA1c")
    assert not names("Hb", "HbA1c")


def test_a_threshold_is_not_compared_until_its_unit_is_known():
    """`unit` sat in the schema, was printed in `report`, and never entered the
    comparison: HbA1c 31 mmol/mol (5.0%) satisfied a ">= 7%" clause, and LDL
    100 mg/dl (2.6 mmol/l) satisfied ">= 4.9 mmol/l". Both are the approving
    direction, because the SI number is the larger one."""
    hba1c = LabValue(span="HbA1c >= 7%", analyte="HbA1c", op=">=", value=7.0, unit="%")
    assert verdict(hba1c, Case(lab_values={"HbA1c": 31.0})) == "unknown"
    assert verdict(hba1c, Case(lab_values={"HbA1c": 31.0},
                               lab_units={"HbA1c": "mmol/mol"})) == "unknown"
    assert verdict(hba1c, Case(lab_values={"HbA1c": 8.0},
                               lab_units={"HbA1c": "%"})) == "satisfied"
    assert verdict(hba1c, Case(lab_values={"HbA1c": 5.0},
                               lab_units={"HbA1c": "%"})) == "violated"
    # A clause that names no unit is unchanged: BMI and a T-Wert have none.
    assert verdict(LabValue(span="BMI >= 28", analyte="BMI", op=">=", value=28.0),
                   Case(lab_values={"BMI": 31.0})) == "satisfied"


def test_two_rows_equally_close_to_the_analyte_decide_nothing():
    """The tie-break was dict order, so the same two facts in the order the
    client happened to serialise them gave opposite verdicts."""
    hb = LabValue(span="Hb >= 10", analyte="Hb", op=">=", value=10.0)
    assert verdict(hb, Case(lab_values={"Hb": 8.0, "hb": 14.0})) == "unknown"
    assert verdict(hb, Case(lab_values={"hb": 14.0, "Hb": 8.0})) == "unknown"


def test_a_case_severity_range_is_judged_on_both_its_ends():
    """`within` compared only `gg.split("-")[0]`, so a patient described as a
    span of severity was judged on their mildest end: "mittelschwere bis
    schwere" satisfied a clause limited to "leichte bis mittelschwere", and
    ECOG 1-3 satisfied ECOG 0-1. The clause side was fixed for this and the
    case side was not."""
    mild = Severity(span="leichte bis mittelschwere Plaque-Psoriasis",
                    level="leichte bis mittelschwere")
    assert verdict(mild, Case(severity="mittelschwere bis schwere Plaque-Psoriasis")) == "violated"
    assert within("ECOG:1-3", "ECOG:0-1") is False
    assert within("NYHA:II-IV", "NYHA:I-II") is False
    # A range genuinely inside the clause's range still passes.
    assert within("NYHA:II", "NYHA:I-II") is True
    assert within("ECOG:0-1", "ECOG:0-2") is True


def test_a_dose_without_a_period_is_not_a_rate():
    """1000 mg and no period was compared against a 40 mg/day ceiling as though
    the period matched, which read as violated, and 40 mg read as satisfied."""
    ceiling = DoseCeiling(span="maximale Dosierung 40 mg täglich", mg=40, per="day")
    assert verdict(ceiling, Case(planned_dose_mg=1000)) == "unknown"
    assert verdict(ceiling, Case(planned_dose_mg=40)) == "unknown"
    assert verdict(ceiling, Case(planned_dose_mg=1000, planned_dose_per="day")) == "violated"


def test_a_dose_ceiling_without_a_quantity_bounds_nothing():
    """Requiring `mg` is what made the model invent one. `gt=0` forbade the zero
    a duration came back as, and the next run answered with 1e-06 -- three of
    six ceilings, including "maximal 6 Zyklen" and "über 2 Jahre" at per_n 730.
    One microgram a day refuses every patient, so the bound turned detectable
    nonsense into a formally valid refusal. Omitted, it abstains."""
    duration = DoseCeiling(span="maximal 6 Zyklen", per="day", per_n=6)
    assert verdict(duration, Case(planned_dose_mg=500, planned_dose_per="day")) == "unknown"
    real = DoseCeiling(span="maximale Dosierung 40 mg täglich", mg=40)
    assert verdict(real, Case(planned_dose_mg=500, planned_dose_per="day")) == "violated"

    from limitatio_compile.compiler import llm

    assert "mg" not in llm.SCHEMA["$defs"]["DoseCeiling"]["required"], \
        "a required field is what the model invents a value for"


def test_a_case_may_not_send_a_period_that_is_not_one():
    """The clause side carries the floor because per_n 0 divides by zero in the
    rate comparison. Without it on the case side, per_n 0 was a 500 out of the
    evaluator and per_n -1 a negative rate at or below every ceiling: 5000 mg
    against a 60 mg ceiling came back satisfied."""
    for n in (0, -1):
        with pytest.raises(ValidationError):
            Case(planned_dose_mg=5000, planned_dose_per="day", planned_dose_per_n=n)


def test_a_line_of_therapy_below_the_first_is_not_a_patient():
    """`_count` derives previous treatments as line - 1, so line 0 gave -1 and
    satisfied a "nothing came before" bound by being fewer than none."""
    with pytest.raises(ValidationError):
        Case(line_of_therapy=0)
    naive = PriorTherapy(span="bei bisher unbehandelten Patienten", max_count=0)
    assert verdict(naive, Case(line_of_therapy=1)) == "satisfied"
    assert verdict(naive, Case(line_of_therapy=3)) == "violated"


@pytest.mark.parametrize(
    ("clause", "case"),
    [
        # A substring fallback and a scale mismatch both produce a False that
        # means nothing, and inverting it read a patient *worse* than the
        # excluded grade as covered.
        (Severity(span="nicht bei schwerer Niereninsuffizienz", level="schwer", negated=True),
         Case(severity="terminale Niereninsuffizienz")),
        # A threshold on an analyte the request never measured.
        (LabValue(span="ohne Thrombozytopenie", analyte="Thrombozyten", op="<", value=150,
                  negated=True),
         Case(lab_values={"Leukozyten": 9.0})),
        # One free-text string against a free-text list, no vocabulary at all.
        (RiskProfile(span="ohne ungünstiges Risikoprofil", any_of=["ungünstig"], negated=True),
         Case(risk_profile="hohes Risiko")),
        (PrescriberSpecialty(span="nicht durch Hausärzte", any_of=["Allgemeine Innere Medizin"],
                             negated=True),
         Case(prescriber_specialty="Praktischer Arzt")),
    ],
)
def test_negation_never_inverts_a_miss_it_cannot_interpret(clause, case):
    assert verdict(clause, case) == "unknown"
    assert [m["span"] for m in report(AllOf(of=[clause]), case)["missing"]] == [clause.span]


def test_an_unstated_prior_outcome_is_a_missing_fact_not_agreement():
    """"either" means "accepts anything" on the clause and "nobody said" on the
    record. Conflating them let a case that merely records the drug satisfy a
    clause requiring that it failed."""
    failed = PriorTherapy(span="nach Versagen von Prednison", any_of=["Prednison"],
                          outcome="failed")
    silent = Case(prior_therapies=[PriorTherapyRecord(name="Prednison")])
    assert verdict(failed, silent) == "unknown"
    stated = Case(prior_therapies=[PriorTherapyRecord(name="Prednison", outcome="failed")])
    assert verdict(failed, stated) == "satisfied"
    other = Case(prior_therapies=[PriorTherapyRecord(name="Prednison", outcome="intolerant")])
    assert verdict(failed, other) == "violated"


def test_a_clause_naming_a_place_is_not_satisfied_by_a_specialty_alone():
    """The failure `institution` was added to fix, and which it still had after
    the field was read: dropping the unknown half let the other half decide."""
    both = PrescriberSpecialty(
        span="durch einen Facharzt für Onkologie in einem Universitätszentrum",
        any_of=["Onkologie"], institution="Universitätszentrum",
    )
    assert verdict(both, Case(prescriber_specialty="Facharzt für Onkologie")) == "unknown"
    assert verdict(both, Case(institution="Universitätszentrum Bern")) == "unknown"
    assert verdict(both, Case(prescriber_specialty="Onkologie",
                              institution="Universitätszentrum Bern")) == "satisfied"
    assert verdict(both, Case(prescriber_specialty="Onkologie",
                              institution="Privatpraxis")) == "violated"


def test_an_institution_only_clause_is_evaluated_at_all():
    """Soliris restricts its indication to university centres and names no
    specialty, so this is the shape the annotated set actually contains."""
    site = PrescriberSpecialty(span="nur in Universitätszentren", institution="Universitätszentrum")
    assert verdict(site, Case(prescriber_specialty="Nephrologie")) == "unknown"
    assert verdict(site, Case(institution="Privatpraxis")) == "violated"
    assert verdict(site, Case(institution="Universitätszentrum Genf")) == "satisfied"


def test_a_diagnosis_needs_a_case_at_least_as_specific_as_the_prose():
    """A Limitatio restricted to type 2 was satisfied by a case recording
    "Diabetes", and a one-character value satisfied 283 of 1,144 compiled
    blocks. The vaguer direction is a missing fact, not a refusal."""
    typed = Diagnosis(span="Diabetes mellitus Typ 2", any_of=["Diabetes mellitus Typ 2"])
    assert verdict(typed, Case(diagnosis=["Diabetes"])) == "unknown"
    assert verdict(typed, Case(diagnosis=["a"])) == "unknown"
    assert verdict(typed, Case(diagnosis=["Diabetes mellitus Typ 2"])) == "satisfied"
    assert verdict(typed, Case(diagnosis=["Mammakarzinom"])) == "violated"


def test_a_satisfied_verdict_reports_nothing_outstanding():
    """The trace is flat, so a disjunction's losing branch appeared under a
    satisfied verdict, which reads as a contradiction."""
    r = report(AnyOf(of=[Diagnosis(span="Chorea Huntington", any_of=["Chorea Huntington"]),
                         Diagnosis(span="Morbus Parkinson", any_of=["Morbus Parkinson"])]),
               Case(diagnosis=["Chorea Huntington"]))
    assert (r["verdict"], r["violated"], r["missing"]) == ("satisfied", [], [])
    # The conditions themselves are still reported: a satisfied verdict has
    # nothing outstanding, which is not the same as having nothing to show.
    assert [c["verdict"] for c in r["conditions"]] == ["satisfied", "violated"]


# --- it must not refuse what the prose allows --------------------------------


def test_a_severity_range_keeps_both_ends_and_compares_on_the_scale():
    """"mittelschwer bis schwer" collapsed to its lower end, and `within`
    carried a hardcoded order with no word grades in it, so a block limited to
    that range against a patient recording "schwer" came back violated."""
    assert canon("mittelschwerer bis schwerer") == "SCHWERE:MITTEL-SCHWER"
    clause = Severity(span="mittelschwerer bis schwerer Plaque-Psoriasis",
                      level="mittelschwerer bis schwerer")
    assert verdict(clause, Case(severity="schwer")) == "satisfied"
    assert verdict(clause, Case(severity="leicht")) == "violated"


def test_a_scale_named_without_a_grade_decides_nothing():
    """"NYHA" against "NYHA" is two statements that a scale applies, and string
    equality read it as an agreement about a patient."""
    assert within("NYHA", "NYHA") is None
    assert verdict(Severity(span="NYHA-Klasse", level="NYHA"), Case(severity="NYHA")) == "unknown"


def test_the_vocabulary_is_consulted_before_the_lexical_fallback():
    """The guard `named_therapy` rests on this lookup, so a real drug inside a
    longer phrase has to resolve: the sample carries Cabozantinib."""
    from limitatio_core.atc import default

    v = default()
    assert v is not None, "the tracked sample must build an index"
    assert v.known("Cabozantinib")
    assert v.known("Behandlung mit Cabozantinib")  # the word-by-word fallback
    assert not v.known("Progression")


# --- the compile-side guard --------------------------------------------------


def test_named_therapy_drops_a_requirement_that_names_no_therapy():
    junk = PriorTherapy(span="bei Progression der Krankheit", any_of=["Progression"],
                        outcome="failed")
    assert named_therapy([junk]) == []


def test_named_therapy_narrows_rather_than_dropping_when_one_name_resolves():
    mixed = PriorTherapy(span="nach Cabozantinib bei Progression",
                         any_of=["Cabozantinib", "Progression"])
    kept = named_therapy([mixed])
    assert [c.any_of for c in kept] == [["Cabozantinib"]]


def test_named_therapy_never_drops_an_exclusion():
    """Losing an exclusion is a silent approval; keeping an unresolvable one
    costs an unknown. The asymmetry is deliberate and was unasserted."""
    forbidden = PriorTherapy(span="Ohne vorgängige Therapie mit Substanz X",
                             any_of=["Substanz X"], negated=True)
    assert named_therapy([forbidden]) == [forbidden]


def test_named_therapy_keeps_a_count_that_names_nothing():
    """"mindestens zwei Therapien" names no drug and still states a claim."""
    counted = PriorTherapy(span="mindestens zwei Therapien", min_count=2)
    assert named_therapy([counted]) == [counted]


def test_the_value_space_filters_reach_inside_a_disjunction():
    """`negate` always walked into `of` and these did not, so junk inside an
    `AnyOf` escaped the vocabulary entirely. A disjunction the filter reduces to
    one member is unwrapped, because a group of one is `AllOf` with extra steps
    and `dedupe`'s unwrapping has already run by the time a filter empties it."""
    group = AnyOf(of=[PriorTherapy(span="nach Cabozantinib", any_of=["Cabozantinib"]),
                      PriorTherapy(span="bei Progression", any_of=["Progression"])])
    kept = named_therapy([group])
    assert [(c.kind, c.any_of) for c in kept] == [("prior_therapy", ["Cabozantinib"])]


def test_a_filter_does_not_rewrite_the_caller_s_models():
    """These used to only select and now narrow, so mutating in place changed
    the contract for everything upstream holding the same objects."""
    inner = [PriorTherapy(span="nach Cabozantinib", any_of=["Cabozantinib"]),
             PriorTherapy(span="bei Progression", any_of=["Progression"])]
    group = AnyOf(of=inner)
    named_therapy([group])
    assert [c.span for c in group.of] == [c.span for c in inner], "the group was rewritten"


def test_the_guards_count_what_they_drop():
    """A span rejection is counted and gates CI; these were counted nowhere, so
    tightening a value space looked free.

    Through the module rather than the name imported above, because
    `test_boundary` drops every `limitatio_compile` module from `sys.modules`,
    so a counter read after it would belong to a different module object than
    the function that incremented it."""
    from limitatio_compile.compiler import guards

    guards.reset_drops()
    guards.named_therapy([PriorTherapy(span="bei Progression", any_of=["Progression"])])
    guards.named_therapy([PriorTherapy(span="nach Cabozantinib bei Progression",
                                         any_of=["Cabozantinib", "Progression"])])
    assert guards.drops() == {"named_therapy": 1, "named_therapy_narrowed": 1}


def test_a_predicate_that_refuses_everybody_is_reported():
    """A block that no patient can satisfy looks exactly like a strict one, so
    nothing noticed until the artifact was queried by hand. Two ANDed specialty
    clauses are the measured shape: the case field holds one title."""
    from limitatio_core.evaluate import contradictions

    crossed = AllOf(of=[Age(span="ab 18 Jahren", min_years=18),
                        Age(span="bis 17 Jahren", max_years=17)])
    assert contradictions(crossed) == ["age bands require at least 18.0 and at most 17.0"]

    two_titles = AllOf(of=[PrescriberSpecialty(span="Facharzt für Endokrinologie",
                                               any_of=["Endokrinologie / Diabetologie"]),
                           PrescriberSpecialty(span="Facharzt für Rheumatologie",
                                               any_of=["Rheumatologie"])])
    assert contradictions(two_titles), "two titles against one case field cannot both hold"

    fine = AllOf(of=[Age(span="ab 18 Jahren", min_years=18),
                     PrescriberSpecialty(span="Facharzt für Onkologie",
                                         any_of=["Medizinische Onkologie"])])
    assert contradictions(fine) == []


def test_specialty_clauses_collapse_into_the_disjunction_the_prose_states():
    """Evenity's prose is a list -- "einem Facharzt für Endokrinologie oder -
    einem Facharzt für Rheumatologie oder -" -- one title per bullet, so the
    splitter produced a clause each and the chain conjoined them into a block
    that refused every prescriber."""
    from limitatio_compile.compiler import guards
    from limitatio_core.evaluate import contradictions

    clauses = [PrescriberSpecialty(span="Facharzt für Endokrinologie",
                                   any_of=["Endokrinologie / Diabetologie"]),
               PrescriberSpecialty(span="Facharzt für Rheumatologie", any_of=["Rheumatologie"])]
    merged = guards.one_prescriber(clauses)
    assert len(merged) == 1
    assert merged[0].any_of == ["Endokrinologie / Diabetologie", "Rheumatologie"]
    assert contradictions(AllOf(of=merged)) == []


def test_an_institution_clause_is_not_merged_away():
    """Soliris asks for a specialist *and* a university centre, which is a
    genuine conjunction, so only the title-bearing clauses collapse."""
    from limitatio_compile.compiler import guards

    clauses = [PrescriberSpecialty(span="Facharzt für Nephrologie", any_of=["Nephrologie"]),
               PrescriberSpecialty(span="nur in Universitätszentren",
                                   institution="Universitätszentrum")]
    assert len(guards.one_prescriber(clauses)) == 2


def test_a_specialty_capture_goes_through_the_vocabulary():
    """The raw capture ran to the next punctuation, so it swallowed the
    conjunction and the verb, and 179 of 344 values in the shipped artifact
    were exactly 60 characters, the regex cap."""
    from limitatio_compile.compiler.rules import conditions

    out = conditions("Die Behandlung muss durch einen Facharzt für Endokrinologie oder "
                      "Rheumatologie erfolgen")
    spec = [c for c in out if c.kind == "prescriber_specialty"]
    assert [c.any_of for c in spec] == [["Endokrinologie / Diabetologie", "Rheumatologie"]]


def test_a_predicate_that_restricts_nothing_is_refused():
    """Seven of the nine kinds already refuse to be built empty. `age` did not,
    and a bound-less age is true of every patient who states one -- as a block's
    only condition, an unconditional approval that no span check can see,
    because the span is real prose and only the fields are empty.

    Measured when it was added: zero in the shipped artifacts, one in each of
    eight predictions files in `eval/`, so roughly one per fifty-block run.
    """
    from limitatio_core.schema import Age
    from pydantic import ValidationError

    assert Age(span="ab 18 Jahren", min_years=18)
    assert Age(span="bis 4 Jahren", max_years=4)
    with pytest.raises(ValidationError, match="bounds the age"):
        Age(span="jedes Alter")


def test_a_prescriber_disjunction_needs_no_field_of_its_own():
    """"Facharzt *oder* Universitätsklinik" is five blocks of the annotated
    sample against Soliris's one genuine "and". The connective belongs in the
    tree rather than in a flag on the kind: one `PrescriberSpecialty` carrying
    both halves is the conjunction, and two of them under `AnyOf` is the
    disjunction, which is the same mechanism every other disjunction uses.
    """
    from limitatio_core.evaluate import evaluate
    from limitatio_core.schema import AnyOf, Case, PrescriberSpecialty

    spec = PrescriberSpecialty(span="Facharzt für Dermatologie",
                               any_of=["Dermatologie und Venerologie"])
    inst = PrescriberSpecialty(span="Universitätsklinik", institution="Universitätsklinik")
    both = PrescriberSpecialty(span="beides", any_of=["Dermatologie und Venerologie"],
                               institution="Universitätsklinik")
    either = AnyOf(of=[spec, inst])

    only_spec = Case(prescriber_specialty="Dermatologie und Venerologie")
    assert evaluate(both, only_spec) is None, "the conjunction still wants the centre"
    assert evaluate(either, only_spec) is True
    assert evaluate(either, Case(institution="Universitätsklinik")) is True
    assert evaluate(either, Case()) is None
    assert evaluate(either, Case(prescriber_specialty="Urologie",
                                 institution="Bezirksspital")) is False


def test_monotherapy_is_the_clause_nobody_could_write():
    """`CombinationPartner` names one partner, so "als Monotherapie" and "kein
    weiteres systemisches Arzneimittel" had no expression -- and a clause nobody
    can write is a clause nobody can violate, so a patient on a forbidden
    combination had nothing to fail and the block read as satisfied. Six entries
    over six blocks in round 1, seventeen in the round before.

    The negated form is a requirement to be combined with something unnamed,
    which the texts do state as "nur in Kombination".
    """
    from limitatio_core.evaluate import contradictions, evaluate
    from limitatio_core.schema import AnyOf, Case, CombinationPartner, Monotherapy

    alone = Monotherapy(span="als Monotherapie")
    assert evaluate(alone, Case()) is None, "silence is a gap, not compliance"
    assert evaluate(alone, Case(combination_partners=[])) is True
    assert evaluate(alone, Case(combination_partners=["Rituximab"])) is False

    combined = Monotherapy(span="nur in Kombination", negated=True)
    assert evaluate(combined, Case(combination_partners=["Rituximab"])) is True
    assert evaluate(combined, Case(combination_partners=[])) is False

    # Alone and with-a-partner is a real contradiction in one conjunction and a
    # real choice across two routes, which is how the prose usually states it.
    withx = CombinationPartner(span="in Kombination mit Rituximab", partner="Rituximab")
    assert contradictions(AllOf(of=[alone, withx]))
    assert contradictions(AnyOf(of=[AllOf(of=[alone]), AllOf(of=[withx])])) == []


def test_a_washout_window_is_not_a_lifetime_exclusion():
    """Keytruda forbids a checkpoint inhibitor *within* a window and Oyavas
    measures its window from the end of the prior therapy. With no time relation
    on `PriorTherapy` both compiled as "never had it", which is not a gap but a
    wrong answer in the direction that costs coverage: it refuses patients the
    prose covers. Fourteen temporal entries over ten blocks in round 1, and this
    is the one that answers wrongly rather than abstaining.
    """
    from limitatio_core.evaluate import evaluate, report
    from limitatio_core.schema import Case, PriorTherapy, PriorTherapyRecord

    lifetime = PriorTherapy(span="keine vorherige Behandlung", any_of=["Pembrolizumab"],
                            negated=True)
    washout = PriorTherapy(span="innerhalb der letzten 6 Monate", any_of=["Pembrolizumab"],
                           negated=True, within_months=6)
    had = lambda m: Case(prior_therapies=[PriorTherapyRecord(name="Pembrolizumab",
                                                             ended_months_ago=m)])

    # Inside the window both agree, and they must: the exposure is recent.
    assert evaluate(lifetime, had(3)) is False
    assert evaluate(washout, had(3)) is False

    # Outside it they diverge, and this is the patient the change exists for.
    assert evaluate(lifetime, had(24)) is False, "the old reading refuses"
    assert evaluate(washout, had(24)) is True

    # An undated therapy could fall either side, so the clause asks rather than
    # guesses, and the span turns up in `missing` for the request to answer.
    assert evaluate(washout, had(None)) is None
    assert report(washout, had(None))["missing"] == [
        {"span": "innerhalb der letzten 6 Monate", "kind": "prior_therapy"}]

    # Nothing about the untimed readings changes.
    assert evaluate(washout, Case(prior_therapies=[])) is True
    assert evaluate(washout, Case()) is None
