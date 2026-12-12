import pathlib

import pytest
from proviso.schema import Age, AllOf
from proviso_compile import baseline, pull, segment, spans

SNAP = pathlib.Path(__file__).parent.parent / "data" / "sl-2026-12.json.gz"


def test_raw_less_than_is_not_stripped_as_a_tag():
    """The source carries unescaped '<' in thresholds. A greedy tag regex eats
    real conditions; this is the regression that found it."""
    html = "Bei schwerem Mangel (<25 nmol/l bzw. <10 ng/ml) bei Erwachsenen.<br>Weiter."
    assert "Erwachsenen" in segment.plain(html)
    assert "<25 nmol/l" in segment.plain(html)


def test_verify_rejects_an_invented_span():
    node = AllOf(of=[Age(span="bei Patienten mit ECOG 0-1", min_years=18)])
    assert spans.verify(node, "Für die Behandlung bei Erwachsenen.") == [
        "bei Patienten mit ECOG 0-1"
    ]


def test_verify_tolerates_wrapped_whitespace():
    node = AllOf(of=[Age(span="bei   Erwachsenen", min_years=18)])
    assert spans.verify(node, "Behandlung bei\nErwachsenen.") == []


@pytest.mark.skipif(not SNAP.exists(), reason="no snapshot")
def test_no_span_violations_across_the_corpus():
    for b in pull.blocks(pull.load(SNAP)):
        lim = baseline.compile_block(b)
        if lim.entry:
            assert spans.verify(lim.entry, lim.text) == []
