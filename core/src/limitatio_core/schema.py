"""Condition types, the patient case, and the compiled Limitatio container.

Condition kinds are the ones the real SL texts actually use. Every condition carries the
verbatim span it was compiled from, which is what spans.py checks.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

DosePer = Literal["day", "week", "month", "administration"]
LabOp = Literal["<", "<=", ">", ">=", "=="]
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
    # At least one, because an empty list silently disables the negation guard
    # and inverts the clause. `compiler.negate` sets the flag by checking that a
    # German cue precedes the concept it scopes over; with no concept there is
    # nothing to scope over, so it leaves `negated` false and the predicate ends
    # up *requiring* the therapy the text forbids. Measured on the annotated
    # set, every one of the three polarity failures had `any_of: []`:
    #
    #     Es hat keine vorangehende Behandlung mit PARP-Inhibitoren stattgefunden
    #     -> prior_therapy any_of=[] negated=false
    #
    # which is a silent approval, the one error the whole design exists to
    # avoid. Nothing downstream could catch it: the span is verbatim, so
    # `spans.verify` passes, and it is a real sentence, so `spans.vacuous` does
    # too. Constraining the schema makes the empty list unreachable for a
    # model decoding against it, rather than asking the prompt for one more
    # thing it might ignore.
    any_of: list[str] = Field(min_length=1)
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
    # "alle zwei Wochen" is per="week", per_n=2. Four of the five dose clauses
    # in the annotated sample are intervals, and without this the nearest
    # expressible value is simply wrong rather than approximate.
    per_n: int = 1


class LabValue(Condition):
    """A measured threshold: "Thrombozytenzahl < 150 x 10^9/l", "NT-proBNP >= 600pg/ml".

    Without this the texts' diagnostic criteria have nowhere to go and end up
    mis-typed as a diagnosis, which is where most of the over-production in the
    first Apertus run came from.
    """

    kind: Literal["lab_value"] = "lab_value"
    analyte: str
    op: LabOp
    value: float
    unit: str | None = None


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
    | LabValue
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

    # NaN compares False against every bound, so a NaN dose read as `violated`
    # rather than being refused. Reject it at the edge instead.
    model_config = ConfigDict(allow_inf_nan=False)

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
    planned_dose_per_n: int = 1
    # analyte -> measured value, in the unit the Limitatio states. None means
    # the request is silent, which reads as unknown rather than false.
    lab_values: dict[str, float] | None = None
