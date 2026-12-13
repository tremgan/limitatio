"""Condition types, the patient case, and the compiled Limitatio container.

Condition kinds are the ones the real SL texts actually use. Every condition carries the
verbatim span it was compiled from, which is what spans.py checks.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, Field

DosePer = Literal["day", "week", "month", "administration"]
Outcome = Literal["failed", "intolerant", "either", "no_progression"]


class Condition(BaseModel):
    span: str  # verbatim substring of the Limitatio text
    # "Keine vorherige systemische Behandlung", "Ohne Therapie mit
    # Checkpoint-Inhibitoren". A flag rather than a Not node, because the texts
    # negate a single clause and never a subtree, and because a recursive node
    # would put a cyclic $ref in the schema the model is constrained to.
    negated: bool = False


class Diagnosis(Condition):
    kind: Literal["diagnosis"] = "diagnosis"
    any_of: list[str]  # free text concepts, linked downstream


class Age(Condition):
    kind: Literal["age"] = "age"
    min_years: float | None = None
    max_years: float | None = None


class Severity(Condition):
    kind: Literal["severity"] = "severity"
    level: str


class LineOfTherapy(Condition):
    kind: Literal["line_of_therapy"] = "line_of_therapy"
    min_line: int | None = None
    max_line: int | None = None


class PriorTherapy(Condition):
    kind: Literal["prior_therapy"] = "prior_therapy"
    any_of: list[str]
    outcome: Outcome = "either"


class CombinationPartner(Condition):
    kind: Literal["combination_partner"] = "combination_partner"
    partner: str


class PrescriberSpecialty(Condition):
    kind: Literal["prescriber_specialty"] = "prescriber_specialty"
    any_of: list[str]
    institution: str | None = None


class RiskProfile(Condition):
    kind: Literal["risk_profile"] = "risk_profile"
    any_of: list[str]


class DoseCeiling(Condition):
    kind: Literal["dose_ceiling"] = "dose_ceiling"
    mg: float
    per: DosePer = "day"


class AllOf(BaseModel):
    kind: Literal["all_of"] = "all_of"
    of: list["Node"]


class AnyOf(BaseModel):
    kind: Literal["any_of"] = "any_of"
    of: list["Node"]


AnyCondition = (
    Diagnosis
    | Age
    | Severity
    | LineOfTherapy
    | PriorTherapy
    | CombinationPartner
    | PrescriberSpecialty
    | RiskProfile
    | DoseCeiling
)
Node = Annotated[AnyCondition | AllOf | AnyOf, Field(discriminator="kind")]

AllOf.model_rebuild()
AnyOf.model_rebuild()

# ponytail: negation is a flag on the condition, so NOT (A AND B) cannot be
# expressed. Measured on the 50-block sample: 7 blocks negate, every one of them
# a single clause. Add a Not node when a text negates a group.


def conditions(node) -> list:
    """Every condition under a node, left to right."""
    if node.kind in ("all_of", "any_of"):
        return [x for c in node.of for x in conditions(c)]
    return [node]


class Obligation(BaseModel):
    """Applies after approval, never an entry condition."""

    span: str
    note: str


class PaymentMechanics(BaseModel):
    """Company-to-insurer clauses. Recorded, never evaluated against a patient."""

    span: str


class CrossReference(BaseModel):
    """This block's satisfaction depends on another preparation's Limitatio."""

    span: str
    partner: str


class Limitatio(BaseModel):
    trademark: str
    indication_code: str | None = None
    valid_from: str | None = None
    valid_to: str | None = None
    text: str  # plain text, tags stripped
    entry: Node | None = None
    obligations: list[Obligation] = []
    payment: list[PaymentMechanics] = []
    cross_refs: list[CrossReference] = []
    requires_cost_approval: bool = False
    transmit_code: str | None = None


class PriorTherapyRecord(BaseModel):
    name: str
    outcome: Outcome = "either"


class Case(BaseModel):
    """A patient case. Every field is optional: absent means the request is
    silent on it, which the evaluator reports as unknown rather than false."""

    age_years: float | None = None
    diagnosis: list[str] | None = None
    severity: str | None = None
    line_of_therapy: int | None = None
    prior_therapies: list[PriorTherapyRecord] | None = None
    # None means the request is silent; [] means explicitly no partner, which is
    # a violation rather than a gap. Same distinction for the two lists above.
    combination_partners: list[str] | None = None
    prescriber_specialty: str | None = None
    risk_profile: str | None = None
    planned_dose_mg: float | None = None
    planned_dose_per: DosePer | None = None
