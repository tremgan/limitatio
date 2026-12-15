"""Predicate types, the patient case, and the compiled Limitatio container.

Predicate kinds are the ones the real SL texts actually use. Every predicate carries the
verbatim span it was compiled from, which is what spans.py checks.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from limitatio_core import match
from limitatio_core.vocab import severity as canon_severity
from limitatio_core.vocab import specialty as canon_specialty

# True = the case satisfies the clause, False = it violates it, None = the case
# is silent, so the request is incomplete on this point.
Verdict = bool | None

# Every free-text concept, on both sides of the comparison. `_contains` tests
# `c in r or r in c` and "" is a substring of everything, so one empty string
# anywhere satisfies every condition that reads it: Case(diagnosis=[""]) passed
# a Mammakarzinom requirement, and the API accepted it. Whitespace is stripped
# before the length check, because " " is a substring of every value with a
# space in it and would have been the same hole one character along.
NonEmptyStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]

DosePer = Literal["day", "week", "month", "administration"]
LabOp = Literal["<", "<=", ">", ">=", "=="]
Outcome = Literal["failed", "intolerant", "either", "no_progression"]


class Predicate(BaseModel):
    # NaN compares False against every bound, so a NaN ceiling read as
    # `violated` rather than being refused. The Case rejects it at the edge and
    # so must the predicate, or a compile can write one into the artifact.
    model_config = ConfigDict(allow_inf_nan=False)

    span: NonEmptyStr  # verbatim substring of the Limitatio text
    # "Keine vorherige systemische Behandlung", "Ohne Therapie mit
    # Checkpoint-Inhibitoren". A flag rather than a Not node, because the texts
    # negate a single clause and never a subtree, and because a recursive node
    # would put a cyclic $ref in the schema the model is constrained to.
    negated: bool = False

    def check(self, case: "Case") -> Verdict:
        """Does this case satisfy the clause? Each kind answers for itself.

        The decision lives next to the fields it reads and the validator that
        constrains them, because they are one definition: adding a kind should
        be one class, not an edit in the schema and another in a dispatch chain
        somewhere else that silently keeps working when you forget it.
        """
        raise NotImplementedError(f"{type(self).__name__} decides nothing")

    def absence_is_certain(self, case: "Case") -> bool:
        """Whether a False from `check` means the thing is really not there.

        For a scalar the comparison settles it, so the default is yes. A kind
        reading a list of free-text concepts says no: a non-empty list may name
        the drug by a term the lexical match cannot connect to the Limitatio's
        class name, and under negation that would turn a miss into a silent
        approval. Only an explicitly empty list is evidence of absence.
        """
        return True


class Diagnosis(Predicate):
    kind: Literal["diagnosis"] = "diagnosis"
    any_of: list[NonEmptyStr] = Field(min_length=1)  # free text, linked downstream

    def check(self, case: "Case") -> Verdict:
        return None if case.diagnosis is None else match.contains(case.diagnosis, self.any_of)

    def absence_is_certain(self, case: "Case") -> bool:
        return case.diagnosis == []


class Age(Predicate):
    kind: Literal["age"] = "age"
    min_years: float | None = Field(default=None, ge=0)
    max_years: float | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _bounds_hold(self) -> "Age":
        if (self.min_years is not None and self.max_years is not None
                and self.min_years > self.max_years):
            raise ValueError("age bounds cross, so no patient can satisfy them")
        return self

    def check(self, case: "Case") -> Verdict:
        if case.age_years is None:
            return None
        if self.min_years is not None and case.age_years < self.min_years:
            return False
        return not (self.max_years is not None and case.age_years > self.max_years)


class Severity(Predicate):
    kind: Literal["severity"] = "severity"
    level: NonEmptyStr

    def check(self, case: "Case") -> Verdict:
        if case.severity is None:
            return None
        # "NYHA III und IV" and "NYHA-Klasse III-IV" are the same requirement
        # written two ways; a substring test says they are not.
        want, got = canon_severity(self.level), canon_severity(case.severity)
        if want and got:
            return match.within(got, want)
        return self.level.lower() in case.severity.lower()


class PriorTherapy(Predicate):
    """What came before this prescription: which treatments, and how many.

    One kind rather than two. `line_of_therapy` was separate until it was
    measured: of 14 annotated line spans only 5 name a line ("Erstlinien-",
    "2L+", "second-line"); the other 9 state a count of previous treatments
    ("mindestens eine vorangegangene Therapie erhalten haben", "bisher
    unbehandelten Patienten"), and over three runs 14 of the 15 cross-kind
    confusions in the whole corpus were a model reading one of those nine as a
    prior_therapy while the annotator read it as a line. Two kinds that encode
    the same claim are not two readings, they are one kind with two names, and
    the overlap cost precision in both.

    A line is a count plus one: first line means nothing came before, so
    `min_count=0, max_count=0`; "ab der zweiten Linie" is `min_count=1`.
    """

    kind: Literal["prior_therapy"] = "prior_therapy"
    # Named therapies, and `min_count`/`max_count` how many came before.
    #
    # `any_of` may be empty only when a count bound carries the claim, and
    # never when the condition is negated, because an empty list silently
    # disables the negation guard and inverts the clause. `compiler.negate`
    # sets the flag by checking that a German cue precedes the concept it
    # scopes over; with no concept there is nothing to scope over, so it leaves
    # `negated` false and the predicate ends up *requiring* the therapy the
    # text forbids. Measured on the annotated set, every one of the three
    # polarity failures had `any_of: []`:
    #
    #     Es hat keine vorangehende Behandlung mit PARP-Inhibitoren stattgefunden
    #     -> prior_therapy any_of=[] negated=false
    #
    # which is a silent approval, the one error the whole design exists to
    # avoid. Nothing downstream could catch it: the span is verbatim, so
    # `spans.verify` passes, and it is a real sentence, so `spans.vacuous` does
    # too. Constraining the schema makes that unreachable for a model decoding
    # against it, rather than asking the prompt for one more thing it might
    # ignore.
    any_of: list[NonEmptyStr] = []
    min_count: int | None = Field(default=None, ge=0)
    max_count: int | None = Field(default=None, ge=0)
    outcome: Outcome = "either"

    @model_validator(mode="after")
    def _carries_a_claim(self) -> "PriorTherapy":
        if not self.any_of and self.min_count is None and self.max_count is None:
            raise ValueError("prior_therapy names a therapy, bounds a count, or both")
        if self.negated and not self.any_of:
            raise ValueError("a negated prior_therapy must name what is forbidden")
        # The 70B wrote min_count 1 with max_count 0 for "ab der ersten Linie"
        # and for "1L" on the first run after the merge: no case can satisfy it,
        # so the block is refused whatever the patient looks like.
        if (self.min_count is not None and self.max_count is not None
                and self.min_count > self.max_count):
            raise ValueError("prior_therapy count bounds cross, so nothing can satisfy it")
        return self

    # Tried and reverted 2026-12-15: also refusing a count-only therapy whose
    # span carries a negation cue. A refusal answered with a count names nothing
    # for `compiler.negate` to scope over, so the flag stays false and the
    # exclusion compiles into the requirement it forbids -- two silent approvals
    # on the case set, and the merge is what made it reachable. Both repairs
    # measured worse than the disease:
    #
    #   dropped in the chain   silent approvals 3 -> 4, det recall 77.1 -> 73.6.
    #     The orphaned clause had been failing for the wrong reason and
    #     accidentally refusing; removing it let the block read satisfied.
    #   refused in validation  Pydantic AI hands the error back and retries, and
    #     the 70B could not name the therapy in two attempts. All four calls
    #     that exhausted their retries were exclusions -- "Keine vorherige
    #     systemische Behandlung", "Ohne Therapie mit Checkpoint-Inhibitoren",
    #     "Es hat keine vorangehende Behandlung mit PARP-Inhibitoren" -- so the
    #     constraint deleted the clauses it existed to protect. det f1 57.3
    #     against 67.1 for the same prompts without it.
    #
    # The rule is right and the enforcement point is wrong: the constraint
    # reaches the model only as English in a retry message, because a
    # model_validator is absent from model_json_schema and therefore from the
    # grammar. Until a clause can be *shaped* so that a negated therapy must
    # carry a name, refusing it only trades a wrong answer for no answer.

    def _count(self, case: "Case") -> Verdict:
        """How many treatments came before, against this condition's bounds.

        Two case fields can answer it and they disagree in kind, not in fact: a
        request that states "2L+" says the line directly, while one that lists
        the therapies says it by length. The line is preferred because it is
        what the prose and the request both use, and because a therapy list is
        routinely incomplete -- a short list would understate the count and
        refuse a case the text allows. Line n means n-1 treatments before.
        """
        if case.line_of_therapy is not None:
            n = case.line_of_therapy - 1
        elif case.prior_therapies is not None:
            n = len(case.prior_therapies)
        else:
            return None
        if self.min_count is not None and n < self.min_count:
            return False
        return not (self.max_count is not None and n > self.max_count)

    def check(self, case: "Case") -> Verdict:
        if self.min_count is not None or self.max_count is not None:
            v = self._count(case)
            # A count that fails settles it; one that passes still has to clear
            # the names, when the condition carries both.
            if v is not True:
                return v
            if not self.any_of:
                return True
        if case.prior_therapies is None:
            return None
        usable = [
            p for p in case.prior_therapies
            if self.outcome in ("either", p.outcome) or p.outcome == "either"
        ]
        if any(match.contains([p.name], self.any_of) for p in usable):
            return True
        return match.by_code([p.name for p in usable], self.any_of)

    def absence_is_certain(self, case: "Case") -> bool:
        return case.prior_therapies == []


class CombinationPartner(Predicate):
    kind: Literal["combination_partner"] = "combination_partner"
    partner: NonEmptyStr

    def check(self, case: "Case") -> Verdict:
        if case.combination_partners is None:
            return None
        if match.contains(case.combination_partners, [self.partner]):
            return True
        return match.by_code(case.combination_partners, [self.partner])

    def absence_is_certain(self, case: "Case") -> bool:
        return case.combination_partners == []


class PrescriberSpecialty(Predicate):
    """Who may prescribe, and where.

    Either half can carry the clause on its own. Soliris restricts its
    indication to "Universitätszentren oder ... Kantonsspitälern" and names no
    specialty at all, which is why `any_of` may be empty when `institution` is
    set -- the annotated set has exactly that, and a blanket non-empty bound on
    `any_of` would have made the real clause unrepresentable.
    """

    kind: Literal["prescriber_specialty"] = "prescriber_specialty"
    any_of: list[NonEmptyStr] = []
    institution: NonEmptyStr | None = None

    @model_validator(mode="after")
    def _restricts_something(self) -> "PrescriberSpecialty":
        if not self.any_of and self.institution is None:
            raise ValueError("a prescriber restriction names a specialty, an institution, or both")
        return self

    def check(self, case: "Case") -> Verdict:
        parts = [self._specialty(case), self._institution(case)]
        parts = [v for v in parts if v is not None]
        if not parts:
            return None
        return False not in parts

    def _specialty(self, case: "Case") -> Verdict:
        if not self.any_of:
            return None
        if case.prescriber_specialty is None:
            return None
        want = {t for v in self.any_of for t in canon_specialty(v)}
        got = set(canon_specialty(case.prescriber_specialty))
        if want and got:
            return bool(want & got)
        return match.contains([case.prescriber_specialty], self.any_of)

    def _institution(self, case: "Case") -> Verdict:
        """Lexical, and deliberately not a vocabulary.

        The annotated values are phrases rather than titles -- "Universitätszentrum
        oder Kantonsspital", "zertifizierte kardiologische Weiterbildungsstätte
        Kategorie A" -- and inventing a closed list of Swiss hospital categories
        from two examples would be the guess the ATC file warns about.
        """
        if self.institution is None or case.institution is None:
            return None
        return match.contains([case.institution], [self.institution])

    def absence_is_certain(self, case: "Case") -> bool:
        # Free text on both sides with no vocabulary behind the institution and
        # only a partial one behind the specialty, so a miss is not absence: it
        # is the lexical gap. Under negation this keeps the clause unknown
        # rather than inverting a miss into a silent approval.
        return False


class RiskProfile(Predicate):
    kind: Literal["risk_profile"] = "risk_profile"
    any_of: list[NonEmptyStr] = Field(min_length=1)

    def check(self, case: "Case") -> Verdict:
        if case.risk_profile is None:
            return None
        return match.contains([case.risk_profile], self.any_of)

    def absence_is_certain(self, case: "Case") -> bool:
        # One free-text string against a free-text list, with no vocabulary at
        # all. A miss says nothing, so negation must not invert it: verified
        # before this, `RiskProfile(any_of=["ungünstig"], negated=True)` against
        # a case recording "hohes Risiko" came back satisfied.
        return False


class DoseCeiling(Predicate):
    kind: Literal["dose_ceiling"] = "dose_ceiling"
    # A ceiling of zero is not a ceiling. It is what the model writes when it
    # reads a duration as a dose: "über 2 Jahre" came back as mg 0.0, per
    # month, per_n 24, and two blocks produced mg 0.0 with no quantity in the
    # span at all. per_n 0 is worse than wrong, it divides by zero in the rate
    # comparison: "maximal 6 Zyklen" produced per_n 0.
    mg: float = Field(gt=0)
    per: DosePer = "day"
    # "alle zwei Wochen" is per="week", per_n=2. Four of the five dose clauses
    # in the annotated sample are intervals, and without this the nearest
    # expressible value is simply wrong rather than approximate.
    per_n: int = Field(default=1, ge=1)

    def check(self, case: "Case") -> Verdict:
        if case.planned_dose_mg is None:
            return None
        if case.planned_dose_per is None:
            # Borrowing the clause's own period was deciding where it should
            # abstain: 1000 mg with no period stated read as 1000 mg per day
            # against a 40 mg/day ceiling and came back violated, and 40 mg with
            # no period came back satisfied. A quantity is not a rate.
            return None
        per = case.planned_dose_per
        rate = match.per_day(case.planned_dose_mg, per, case.planned_dose_per_n)
        limit = match.per_day(self.mg, self.per, self.per_n)
        if rate is not None and limit is not None:
            return rate <= limit
        # One side is per-administration: only comparable to the same period.
        if per != self.per or case.planned_dose_per_n != self.per_n:
            return None
        return case.planned_dose_mg <= self.mg


class LabValue(Predicate):
    """A measured threshold: "Thrombozytenzahl < 150 x 10^9/l", "NT-proBNP >= 600pg/ml".

    Without this the texts' diagnostic criteria have nowhere to go and end up
    mis-typed as a diagnosis, which is where most of the over-production in the
    first Apertus run came from.
    """

    kind: Literal["lab_value"] = "lab_value"
    analyte: NonEmptyStr
    op: LabOp
    value: float
    unit: NonEmptyStr | None = None

    def check(self, case: "Case") -> Verdict:
        if case.lab_values is None:
            return None
        # The closest key, not the first one. Two keys can both match loosely --
        # "NT-proBNP" and "proBNP" against an analyte of "BNP" -- and taking
        # whichever came first made the verdict depend on dict order.
        hits = [(n, v) for n, v in case.lab_values.items() if match.contains([n], [self.analyte])]
        if not hits:
            return None  # the request names lab values but not this one
        _, measured = min(hits, key=lambda kv: abs(len(kv[0]) - len(self.analyte)))
        return match.OPS[self.op](measured, self.value)


class AllOf(BaseModel):
    kind: Literal["all_of"] = "all_of"
    of: list["Node"]


class AnyOf(BaseModel):
    kind: Literal["any_of"] = "any_of"
    of: list["Node"]


AnyPredicate = (
    Diagnosis
    | Age
    | Severity
    | PriorTherapy
    | CombinationPartner
    | PrescriberSpecialty
    | RiskProfile
    | DoseCeiling
    | LabValue
)
Node = Annotated[AnyPredicate | AllOf | AnyOf, Field(discriminator="kind")]

AllOf.model_rebuild()
AnyOf.model_rebuild()

# ponytail: negation is a flag on the condition, so NOT (A AND B) cannot be
# expressed. Measured on the 50-block sample: 7 blocks negate, every one of them
# a single clause. Add a Not node when a text negates a group.


def predicates(node) -> list:
    """Every predicate under a node, left to right."""
    if node.kind in ("all_of", "any_of"):
        return [x for c in node.of for x in predicates(c)]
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
    model_config = ConfigDict(allow_inf_nan=False)

    name: NonEmptyStr
    outcome: Outcome = "either"


class Case(BaseModel):
    """A patient case. Every field is optional: absent means the request is
    silent on it, which the evaluator reports as unknown rather than false."""

    # NaN compares False against every bound, so a NaN dose read as `violated`
    # rather than being refused. Reject it at the edge instead.
    model_config = ConfigDict(allow_inf_nan=False)

    age_years: float | None = Field(default=None, ge=0)
    diagnosis: list[NonEmptyStr] | None = None
    severity: NonEmptyStr | None = None
    line_of_therapy: int | None = None
    prior_therapies: list[PriorTherapyRecord] | None = None
    # None means the request is silent; [] means explicitly no partner, which is
    # a violation rather than a gap. Same distinction for the two lists above.
    combination_partners: list[NonEmptyStr] | None = None
    prescriber_specialty: NonEmptyStr | None = None
    # Where the prescription is written. `PrescriberSpecialty.institution` has
    # been in the schema, in the prompt and in the annotations from the start
    # and nothing ever read it, so a clause restricting a drug to university
    # centres evaluated as the specialty test alone.
    institution: NonEmptyStr | None = None
    risk_profile: NonEmptyStr | None = None
    planned_dose_mg: float | None = Field(default=None, ge=0)
    planned_dose_per: DosePer | None = None
    planned_dose_per_n: int = 1
    # analyte -> measured value, in the unit the Limitatio states. None means
    # the request is silent, which reads as unknown rather than false.
    lab_values: dict[NonEmptyStr, float] | None = None
