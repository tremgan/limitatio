"""Negation from the span, for both compilers.

Neither sets the flag on its own, and every disagreement was in the direction
that approves a case the text refuses.
"""

from typing import Annotated

from limitatio_compile.compiler.guards import negate
from limitatio_core.schema import AnyPredicate
from pydantic import Field, TypeAdapter

LEAF = TypeAdapter(Annotated[AnyPredicate, Field(discriminator="kind")])


def one(**kw):
    return negate([LEAF.validate_python(kw)])[0].negated


def test_cue_before_the_concept_negates():
    assert one(kind="prior_therapy", any_of=["systemische Behandlung"],
               span="Keine vorherige systemische Behandlung für ES-SCLC")
    assert one(kind="prior_therapy", any_of=["Checkpoint-Inhibitoren"],
               span="Ohne Therapie mit Checkpoint-Inhibitoren innerhalb der letzten 12 Monate")
    assert one(kind="diagnosis", any_of=["Mammakarzinom"],
               span="Es liegt kein aktives, inflammatorisches Mammakarzinom vor")


def test_cue_after_the_concept_does_not():
    # `keine` negates the control achieved, not the partner. Flipping this
    # would forbid a combination the text requires.
    assert not one(kind="combination_partner", partner="Metformin",
                   span="In Kombination mit Metformin, wenn mit diesen Behandlungen "
                        "keine ausreichende Kontrolle erreicht wird")


def test_nicht_is_not_a_cue():
    # an outcome, not a negation
    assert not one(kind="prior_therapy", any_of=["herkömmliche Behandlung"],
                   span="falls die herkömmliche Behandlung nicht genügend wirksam ist")
    # and welded into the disease name
    assert not one(kind="diagnosis", any_of=["nicht-kleinzelliges Bronchialkarzinom"],
                   span="beim nicht-kleinzelligen Bronchialkarzinom")


def test_numeric_kinds_are_left_alone():
    # the claim is the bound, and there is no concept for a cue to precede
    assert not one(kind="age", max_years=18.0, span="Patienten ohne Vollendung des 18. Lebensjahres")


def test_an_existing_flag_is_never_cleared():
    c = LEAF.validate_python({"kind": "diagnosis", "any_of": ["Akne"], "span": "Akne", "negated": True})
    assert negate([c])[0].negated


def test_mit_oder_ohne_is_indifference_not_negation():
    # the feature is irrelevant, not forbidden; negating it cost a correct
    # `violated` verdict on the Keppra case
    assert not one(kind="diagnosis", any_of=["sekundäre Generalisierung"],
                   span="Zur Zusatzbehandlung von partiellen Anfällen mit oder ohne "
                        "sekundäre Generalisierung")
