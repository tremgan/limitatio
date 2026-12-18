from limitatio_compile import spans
from limitatio_compile.segment import MARKUP
from limitatio_core.schema import Age, AllOf


def test_raw_less_than_is_not_stripped_as_a_tag():
    """The source carries unescaped '<' in thresholds. A greedy tag regex eats
    real conditions; this is the regression that found it."""
    html = "Bei schwerem Mangel (<25 nmol/l bzw. <10 ng/ml) bei Erwachsenen.<br>Weiter."
    assert "Erwachsenen" in MARKUP.plain(html)
    assert "<25 nmol/l" in MARKUP.plain(html)


def test_verify_rejects_an_invented_span():
    node = AllOf(of=[Age(span="bei Patienten mit ECOG 0-1", min_years=18)])
    assert spans.verify(node, "Für die Behandlung bei Erwachsenen.") == [
        "bei Patienten mit ECOG 0-1"
    ]


def test_verify_tolerates_wrapped_whitespace():
    node = AllOf(of=[Age(span="bei   Erwachsenen", min_years=18)])
    assert spans.verify(node, "Behandlung bei\nErwachsenen.") == []


def test_no_span_violations_across_the_sample(blocks):
    """Over the regex rules, whose spans are matched substrings and so pass
    by construction. It is the check on `verify` and on `MARKUP.plain` agreeing
    about the text, not on the rules: a tag regex that ate a condition shows up
    here as a span that is no longer in its own source."""
    from limitatio_compile.compiler import rules

    for b in blocks:
        lim = rules.compile_block(b)
        if lim.entry:
            assert spans.verify(lim.entry, lim.text) == []


def test_a_span_that_is_only_a_connective_cites_nothing():
    """Pointing made this reachable. A sliced span is verbatim by construction,
    so `verify` can never fire, and a mis-aimed index lands on the "UND"
    between two clauses and passes every check that asks whether the text is
    real. Observed three times in one block."""
    from limitatio_core.schema import AllOf, Diagnosis, LabValue

    junk = AllOf(of=[
        LabValue(span="UND", analyte="Hämoglobin", op=">", value=1),
        Diagnosis(span=" – ", any_of=["aHUS"]),
    ])
    assert len(spans.vacuous(junk)) == 2

    real = AllOf(of=[LabValue(span="Thrombozytenzahl < 150 x 109/l",
                              analyte="Thrombozytenzahl", op="<", value=150)])
    assert spans.vacuous(real) == []


def test_the_quoted_number_must_stand_alone():
    """Stripping every non-digit and testing for a substring let value 1 pass
    against "N18.1 - N18.4", which becomes "181184"."""
    from limitatio_core.schema import AllOf, LabValue

    node = AllOf(of=[LabValue(span="Stadiums gemäss der glomerulären Filtrationsrate (N18.1 – N18.4)",
                              analyte="eGFR", op="<", value=60)])
    assert spans.unsupported(node), "60 is not in that span"
