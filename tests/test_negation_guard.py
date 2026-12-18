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
from limitatio_compile.compiler.guards import negate
from limitatio_core.schema import Age, PrescriberSpecialty, PriorTherapy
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


def test_the_grammar_carries_every_bound_that_is_not_cross_field():
    """What the model is decoded against has to carry the constraint, or it only
    applies after the answer is already written.

    Field-level bounds survive into `model_json_schema` and therefore into the
    tool schema Pydantic AI sends. Cross-field rules do not: JSON Schema cannot
    say "any_of may be empty only when a count is set" in a form these backends
    honour, so those three stay validators, enforced by a reject on `remote` and
    by a retry in the agent. Asserted per field so a tightening that silently
    fails to reach the model shows up here.
    """
    import json

    from limitatio_compile.compiler import llm

    defs = llm.SCHEMA["$defs"]

    def spec(model, field):
        return json.dumps(defs[model]["properties"][field])

    assert '"minItems": 1' in spec("Diagnosis", "any_of")
    assert '"minItems": 1' in spec("RiskProfile", "any_of")
    assert '"minLength": 1' in spec("Diagnosis", "any_of")
    assert '"minLength": 1' in spec("CombinationPartner", "partner")
    assert '"minLength": 1' in spec("Severity", "level")
    assert '"minLength": 1' in spec("LabValue", "analyte")
    assert '"minLength": 1' in spec("PriorTherapy", "any_of")
    assert '"exclusiveMinimum": 0' in spec("DoseCeiling", "mg")
    assert '"minimum": 1' in spec("DoseCeiling", "per_n")
    for model in defs:
        assert '"minLength": 1' in spec(model, "span"), model

    # The three that cannot be shaped, each enforced by a validator instead.
    for kw in ({"any_of": [], "negated": True},
               {"any_of": [], "min_count": 1, "max_count": 0}):
        with pytest.raises(ValidationError):
            PriorTherapy(span=FORBIDDEN[0], **kw)
    with pytest.raises(ValidationError):
        PrescriberSpecialty(span="nur in Universitätszentren", any_of=[], institution=None)
    with pytest.raises(ValidationError):
        Age(span="ab 18 bis 10 Jahren", min_years=18, max_years=10)

def test_crossed_count_bounds_are_unrepresentable():
    """The 70B wrote min_count 1 with max_count 0 for "ab der ersten Linie" and
    for "1L" on the first run after the merge, three objects in one run. No case
    can satisfy that, so the block is refused whatever the patient looks like."""
    with pytest.raises(ValidationError):
        PriorTherapy(span="ab der ersten Linie", any_of=[], min_count=1, max_count=0)
    PriorTherapy(span="als Zweitlinientherapie", any_of=[], min_count=1, max_count=1)
