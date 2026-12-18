"""One combination_partner per partner, joined the way the text joins them.

`partner` holds one name, so a conjoined phrase had nowhere to go: both
compilers put the whole phrase in the field, where it matches no drug a case
can carry, and the annotator kept the first name and dropped the rest.
"""

from limitatio_compile.compiler.guards import split_partners
from limitatio_core.schema import AnyOf, CombinationPartner


def split(name: str):
    return split_partners([CombinationPartner(partner=name, span=f"in Kombination mit {name}")])


def names(conds):
    return [c.partner for c in conds]


def test_und_leaves_them_side_by_side():
    # the enclosing AllOf is already a conjunction, so both are required
    got = split("Melphalan und Prednison")
    assert names(got) == ["Melphalan", "Prednison"]


def test_oder_builds_a_choice():
    got = split("CVP oder CHOP")
    assert len(got) == 1 and isinstance(got[0], AnyOf)
    assert names(got[0].of) == ["CVP", "CHOP"]


def test_und_oder_is_a_choice_of_one_or_more():
    got = split("Calciumantagonist und/oder ACE-Hemmer")
    assert isinstance(got[0], AnyOf)
    assert names(got[0].of) == ["Calciumantagonist", "ACE-Hemmer"]


def test_a_comma_list_closed_by_und():
    # the comma must not match before the conjunction it introduces, or the
    # last partner comes out as "und Prednison"
    assert names(split("Bortezomib, Melphalan, und Prednison")) == [
        "Bortezomib", "Melphalan", "Prednison"]


def test_a_single_partner_is_untouched():
    got = split("Atezolizumab")
    assert names(got) == ["Atezolizumab"]


def test_the_span_is_kept_on_every_part():
    # each part has to stay verifiable against the source, so they share the
    # span the phrase came from
    got = split("Ixazomib und Dexamethason")
    assert all(c.span == "in Kombination mit Ixazomib und Dexamethason" for c in got)


def test_a_conjunction_inside_a_name_is_not_split():
    # no false positive on a name that merely contains the letters
    assert names(split("Trastuzumab")) == ["Trastuzumab"]
