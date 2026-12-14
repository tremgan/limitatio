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


def test_the_constrained_schema_carries_the_bound():
    """What the model is decoded against has to carry it, or the constraint
    only applies after the answer is already written."""
    import json

    from limitatio_compile.compiler import llm

    defs = json.dumps(llm.SCHEMA)
    assert "minItems" in defs, "the output schema does not bound any_of"
