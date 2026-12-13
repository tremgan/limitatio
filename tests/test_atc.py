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
