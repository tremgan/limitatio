"""The coupling between `PriorTherapy.any_of` and the negation guard.

`compiler.negate` is what sets `negated`, because neither compiler sets it
reliably: on the annotated set the model marked one of eight, and every
disagreement ran in the direction that matters. The guard works by checking
that a German negation cue precedes the concept it scopes over -- which means
it needs a concept. An empty `any_of` gives it none, it stays silent, and the
predicate ends up requiring the therapy the text forbids.

That is a silent approval, and nothing downstream catches it: the span is a
verbatim sentence, so neither `spans.verify` nor `spans.vacuous` objects. The
schema has to be what refuses it.
"""

import pytest
from limitatio_compile.compiler import negate
from limitatio_core.schema import PriorTherapy
from pydantic import ValidationError

# All three are real Apertus-70B answers from the dx run, and all three came
# back with `any_of: []` and `negated: false`.
FORBIDDEN = [
    "Es hat keine vorangehende Behandlung mit PARP-Inhibitoren stattgefunden",
    "Ohne Therapie mit Checkpoint-Inhibitoren innerhalb der letzten 12 Monate",
    ("Kein Einsatz bei Progression auf einer vorangegangenen Therapie mit einem "
     "Inhibitor von Cyclin-abhängiger Kinase (CDK) 4 und 6"),
]
NAMED = ["PARP-Inhibitoren", "Checkpoint-Inhibitoren", "Inhibitor von Cyclin-abhängiger Kinase"]


def test_an_empty_any_of_is_unrepresentable():
    """The constraint is the fix. Without it the model can emit this, and did."""
    with pytest.raises(ValidationError):
        PriorTherapy(span=FORBIDDEN[0], any_of=[], outcome="either")


def test_a_count_does_not_let_a_negated_clause_name_nothing():
    """Merging the line of therapy in made `any_of` optional, so the bound had
    to become conditional: a count may carry the claim, but never under
    negation, which is the case the guard exists for."""
    PriorTherapy(span="mindestens zwei Therapien", any_of=[], min_count=2)  # fine
    with pytest.raises(ValidationError):
        PriorTherapy(span=FORBIDDEN[0], any_of=[], min_count=2, negated=True)


@pytest.mark.parametrize(("span", "concept"), list(zip(FORBIDDEN, NAMED, strict=True)))
def test_a_named_concept_lets_the_guard_fire(span, concept):
    """With the concept present the cue has something to scope over, and the
    clause is read as the refusal it is."""
    out = negate([PriorTherapy(span=span, any_of=[concept], outcome="either")])
    assert out[0].negated is True, f"{span!r} forbids {concept}, and the predicate requires it"


def test_the_guard_still_leaves_an_unnegated_clause_alone():
    """The cue has to precede the concept. `kein` scoping over something else
    in the same sentence must not flip a condition it does not govern."""
    span = ("In Kombination mit folgenden Therapieoptionen, wenn mit diesen "
            "Behandlungen keine ausreichende Kontrolle erreicht wird")
    out = negate([PriorTherapy(span=span, any_of=["Metformin"], outcome="either")])
    assert out[0].negated is False, "negating this would forbid a therapy the text requires"


def test_the_bound_is_now_after_the_answer_not_during_it():
    """What merging the two kinds cost, recorded rather than hidden.

    `any_of` used to carry `Field(min_length=1)`, which `model_json_schema`
    turns into `minItems: 1`, so the grammar the model decodes against made an
    empty list unreachable. A count-only prior therapy has to be expressible --
    "mindestens zwei Therapien" names no drug -- so the bound became a
    conditional validator, and JSON Schema cannot express a conditional over
    two fields in a way these backends honour. It is therefore enforced *after*
    the answer: Pydantic AI feeds the validation error back and retries,
    `remote` drops the object and counts it as a reject. Both are weaker than
    unrepresentable, which is the project's own standard, and this is the one
    thing the merge made worse.
    """
    import json

    from limitatio_compile.compiler import llm

    defs = json.dumps(llm.SCHEMA)
    assert "min_count" in defs, "the grammar no longer offers the count the merge added"
    assert "minItems" not in defs, (
        "a grammar bound is back on any_of -- if that is deliberate, this test and the "
        "validator in schema.PriorTherapy are now saying different things"
    )


def test_crossed_count_bounds_are_unrepresentable():
    """The 70B wrote min_count 1 with max_count 0 for "ab der ersten Linie" and
    for "1L" on the first run after the merge, three objects in one run. No case
    can satisfy that, so the block is refused whatever the patient looks like."""
    with pytest.raises(ValidationError):
        PriorTherapy(span="ab der ersten Linie", any_of=[], min_count=1, max_count=0)
    PriorTherapy(span="als Zweitlinientherapie", any_of=[], min_count=1, max_count=1)
