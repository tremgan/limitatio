"""The ATC vocabulary: the mechanical half, and the unknowns it must admit to."""

import json
import pathlib

import pytest
from limitatio_compile.atc import build, delatinise
from limitatio_core.atc import Atc, fold, subsumes

CLASSES = pathlib.Path(__file__).parent.parent / "vocab" / "atc-classes.json"


def test_subsumption_is_a_prefix_test():
    assert subsumes("L01FF", "L01FF02")
    assert subsumes("L01", "L01FF02")
    assert not subsumes("L01FF", "L01EX07")


def test_fold_ignores_punctuation_and_case():
    assert fold("NT-pro BNP") == fold("ntprobnp")
    assert fold("Checkpoint-Inhibitoren") == "checkpointinhibitoren"


def test_delatinise_strips_the_latin_ending_per_word():
    assert delatinise("Pembrolizumabum") == "Pembrolizumab"
    assert delatinise("Insulinum glarginum") == "Insulin glargin"
    assert delatinise("Natrium") == "Natrium", "too short to strip"


def test_a_substance_keeps_every_code_it_appears_under():
    """Nivolumab is L01FF01 alone and L01FY02 inside Opdualag. Taking the last
    one seen loses the single-agent code, which is the one rules cite."""
    items = [
        {"atcCode": "L01FF01", "trademark": "Opdivo",
         "medicinalProducts": [{"ingredients": [{"substance": "Nivolumabum"}]}]},
        {"atcCode": "L01FY02", "trademark": "Opdualag",
         "medicinalProducts": [{"ingredients": [{"substance": "Nivolumabum"}]}]},
    ]
    idx = build(items)
    assert idx["Nivolumab"] == ["L01FF01", "L01FY02"]


@pytest.fixture
def atc():
    drugs = {"Pembrolizumab": ["L01FF02"], "Sunitinib": ["L01EX01"]}
    return Atc(drugs, {r["phrase"]: r["prefixes"] for r in json.loads(CLASSES.read_text())})


def test_a_class_covers_its_members(atc):
    assert atc.covers("Checkpoint-Inhibitoren", "Pembrolizumab") is True
    assert atc.covers("Checkpoint-Inhibitoren", "Sunitinib") is False


def test_an_unknown_either_side_is_unknown_not_false(atc):
    """The whole point. Under negation a False reads as satisfied, so a concept
    the vocabulary cannot resolve must not answer."""
    assert atc.covers("Checkpoint-Inhibitoren", "Aspirin") is None
    assert atc.covers("Erfundene-Klasse", "Pembrolizumab") is None


def test_every_class_entry_is_marked_unreviewed_until_a_human_says_otherwise():
    rows = json.loads(CLASSES.read_text())
    assert rows, "the class vocabulary is empty"
    for r in rows:
        assert set(r) >= {"phrase", "prefixes", "reviewed", "note"}, r["phrase"]
        assert r["prefixes"], r["phrase"]


def test_union_lets_the_precise_compiler_anchor():
    """The rules win every kind they can speak about; the model only fills the
    kinds they never emit. Not a per-condition merge: deciding which side to
    believe when both fire needs evidence nobody has yet."""
    from limitatio_compile.compiler.union import union

    anchor = [{"kind": "age", "span": "Erwachsenen", "min_years": 18}]
    filler = [
        {"kind": "age", "span": "Erwachsenen", "min_years": 21},  # dropped: anchor speaks
        {"kind": "diagnosis", "span": "aHUS", "any_of": ["aHUS"]},  # kept: anchor silent
    ]
    out = union(anchor, filler)
    assert [c["kind"] for c in out] == ["age", "diagnosis"]
    assert out[0]["min_years"] == 18, "the anchor's value survives"


def test_paired_bootstrap_sees_a_difference_two_intervals_would_hide():
    """Per-block variance appears in both arms and cancels inside a draw."""
    from limitatio_compile.compiler.score import paired

    gold = [{"kind": "age", "span": "Erwachsenen", "min_years": 18}]
    worse = [([], gold) for _ in range(40)]
    better = [([dict(gold[0])], gold) for _ in range(40)]
    res = paired(worse, better, strict=True)
    assert res["recall"]["delta"] > 0.9
    assert res["recall"]["decisive"], "a total improvement must exclude zero"


def test_severity_canonicalises_the_eleven_ways_the_sl_writes_nyha():
    from limitatio_core.vocab import severity

    assert severity("NYHA III und IV") == "NYHA:III-IV"
    assert severity("NYHA-Klasse III-IV") == "NYHA:III-IV"
    assert severity("NYHA Class III") == "NYHA:III"
    assert severity("Stadien III-IV") == severity("Stadium III-IV") == "STADIUM:III-IV"
    assert severity("ECOG 0-1") == "ECOG:0-1"
    assert severity("schwere Plaque-Psoriasis") == "SCHWERE:SCHWER"


def test_a_value_outside_the_vocabulary_resolves_to_nothing():
    """The hole this closes: the model returned "any" and "Fachärzte" as
    condition values, lifted from the field descriptions in the prompt."""
    from limitatio_core.vocab import severity, specialty

    assert severity("any") is None
    assert specialty("Fachärzte") == []
    assert specialty("Institution") == []


def test_specialty_keeps_every_title_named():
    """"Facharzt der Gynäkologie oder Onkologie" is two titles. Returning the
    longest match alone narrows the rule to something the text does not say."""
    from limitatio_core.vocab import specialty

    assert specialty("Facharzt der Gynäkologie oder Onkologie") == [
        "Gynäkologie und Geburtshilfe", "Medizinische Onkologie"
    ]


def test_a_title_inside_another_word_is_not_a_match():
    """"Neurologen" contains "urologen"."""
    from limitatio_core.vocab import specialty

    assert specialty("erfahrenen Neurologen") == ["Neurologie"]


def test_the_specialty_vocabulary_is_the_federal_list():
    import json
    import pathlib

    rows = json.loads((pathlib.Path(__file__).parent.parent / "vocab" / "specialties.json").read_text())
    federal = [r for r in rows if not r.get("institution")]
    assert len(federal) == 45, "the SIWF appendix lists 45 titles"
    assert all(r["source"].startswith("SIWF") for r in federal)
