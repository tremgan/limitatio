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
        if case.diagnosis is None:
            return None
        return match.as_specific(case.diagnosis, self.any_of)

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
        # An age with neither bound is true of every patient who states an age,
        # so as a block's only condition it is an unconditional approval. The
        # texts do say "jedes Alter", and a model emits it: eight predictions
        # files in eval/ each carry one, about one per fifty-block run. The
        # span check cannot see it, because the span is real prose and only the
        # fields are empty. Same guard as `PriorTherapy` and
        # `PrescriberSpecialty`: a predicate that restricts nothing is refused
        # rather than compiled, and refusing it is counted.
        if self.min_years is None and self.max_years is None:
            raise ValueError("an age condition bounds the age from below, above, or both")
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

    def absence_is_certain(self, case: "Case") -> bool:
        # Two ways to reach a False that means nothing. The fallback is a
        # substring test, so an excluded "schwer" against a case recording
        # "terminale Niereninsuffizienz" misses and used to invert into
        # satisfied -- a patient worse than the excluded grade reading as
        # covered. And two different scales never compare, so an ECOG case
        # against an NYHA exclusion is False for a reason that is not absence.
        return False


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
    #: A look-back window in months: the claim is about therapy inside it and
    #: says nothing about anything earlier.
    #
    # Without this a washout compiles as a lifetime exclusion, which is not a
    # gap but a wrong answer in the direction that costs coverage. Keytruda
    # forbids a checkpoint inhibitor *within* a window and Oyavas measures its
    # window from the end of the prior therapy; both came out as "never had
    # it", refusing patients the prose covers. Round 1 recorded fourteen
    # temporal entries over ten blocks and this is the one that answers wrongly
    # rather than abstaining.
    #
    # A window the request cannot date abstains rather than guessing, so the
    # worst this does to an unanswerable case is turn a wrong refusal into a
    # request for the date.
    within_months: float | None = Field(default=None, gt=0)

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
        named = [p for p in case.prior_therapies
                 if match.contains([p.name], self.any_of)
                 or match.by_code([p.name], self.any_of)]
        if self.within_months is not None:
            inside = [p for p in named if p.ended_months_ago is not None
                      and p.ended_months_ago <= self.within_months]
            if not inside:
                # A therapy whose date is missing could fall either side, so the
                # clause asks for the date. One that is certainly older than the
                # window does not satisfy a claim about the window, and saying
                # so is what keeps a washout from reading as "never".
                if any(p.ended_months_ago is None for p in named):
                    return None
                return False
            named = inside
        if not named:
            return False
        # "either" means two different things on the two sides: the clause
        # accepts any outcome, the record has not stated one. Conflating them
        # let a case that merely records the drug satisfy a clause requiring
        # that it failed -- the outcome is exactly the sort of missing fact the
        # report exists to ask for.
        if self.outcome == "either" or any(p.outcome == self.outcome for p in named):
            return True
        return None if any(p.outcome == "either" for p in named) else False

    def absence_is_certain(self, case: "Case") -> bool:
        """Certain when the count settled it, uncertain when a name did.

        The two halves differ: a count is arithmetic and exact, a name is a
        lexical match that can miss. Before the merge a line bound was its own
        kind and outside `LIST_CONCEPT`, so a negated one produced a definite
        verdict; afterwards every negated count bound was permanently unknown.
        """
        if (self.min_count is not None or self.max_count is not None) and self._count(case) is False:
            return True
        if self.within_months is not None and case.prior_therapies is not None:
            # Every matching therapy dated and older than the window: the
            # request has positively said there was none inside it, which is the
            # fact a negated washout needs in order to answer at all.
            named = [p for p in case.prior_therapies
                     if match.contains([p.name], self.any_of)
                     or match.by_code([p.name], self.any_of)]
            if named and all(p.ended_months_ago is not None
                             and p.ended_months_ago > self.within_months for p in named):
                return True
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


class Monotherapy(Predicate):
    """The drug alone: no combination partner at all.

    `CombinationPartner` names one partner and either requires or forbids it,
    so "als Monotherapie" and "kein weiteres systemisches Arzneimittel" had no
    expression -- and the direction of that failure is the harmful one. A
    clause nobody can write is a clause nobody can violate, so a patient on a
    forbidden combination had nothing to fail and the block read as satisfied.
    Six entries in round 1 over six blocks, seventeen in the round before it.

    No fields: the claim is about the whole of `combination_partners` rather
    than about any member of it, which is also why a negated
    `CombinationPartner` cannot stand in -- that forbids one named drug and
    this forbids every drug, including the ones the text never thought of.

    `negated` keeps its meaning here and the texts use it: "nur in Kombination"
    is a requirement to be combined with something unnamed.
    """

    kind: Literal["monotherapy"] = "monotherapy"

    def check(self, case: "Case") -> Verdict:
        if case.combination_partners is None:
            return None
        return case.combination_partners == []

    def absence_is_certain(self, case: "Case") -> bool:
        """A stated empty list is a fact, not a lexical miss.

        `check` has already abstained when the request is silent, so by the
        time this is consulted the request named its partners and a `False`
        means they are there.
        """
        return case.combination_partners is not None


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
        """Both halves must hold, and a half the request is silent on is a gap.

        Dropping the Nones lost the difference between "this clause has no
        institution" and "the request did not say where": a clause demanding a
        specialty *and* a university centre read as satisfied from the
        specialty alone, which is the failure `institution` was added to fix.
        """
        parts = [self._specialty(case), self._institution(case)]
        applicable = [v for half, v in zip((self.any_of, self.institution), parts, strict=True)
                      if half]
        if not applicable:
            return None
        if False in applicable:
            return False
        return None if None in applicable else True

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
        return match.as_specific([case.risk_profile], self.any_of)

    def absence_is_certain(self, case: "Case") -> bool:
        # One free-text string against a free-text list, with no vocabulary at
        # all. A miss says nothing, so negation must not invert it: verified
        # before this, `RiskProfile(any_of=["ungünstig"], negated=True)` against
        # a case recording "hohes Risiko" came back satisfied.
        return False


class DoseCeiling(Predicate):
    kind: Literal["dose_ceiling"] = "dose_ceiling"
    # Optional, because requiring it is what made the model invent one. A
    # ceiling of zero is not a ceiling -- it is what comes back when a duration
    # is read as a dose, "über 2 Jahre" as mg 0.0 per month per_n 24 -- so `gt=0`
    # forbade it, and the 70B answered with the smallest float that passes:
    # three of six ceilings in the next run were mg 1e-06, including "maximal 6
    # Zyklen" and "Erhaltungstherapie über 2 Jahre" at per_n 730. One microgram
    # per day is a ceiling no patient can satisfy, so forbidding zero turned a
    # detectable nonsense into a formally valid refusal of everybody.
    #
    # With no value the condition states a period and no quantity, and the
    # evaluator abstains on it. That is a duration wearing this kind, which is
    # the missing kind the corpus scan found -- 47 segments state a therapy
    # duration and nothing can hold one. Abstaining costs precision and not
    # safety, which is the right way round until that kind exists.
    mg: float | None = Field(default=None, gt=0)
    per: DosePer = "day"
    # "alle zwei Wochen" is per="week", per_n=2. Four of the five dose clauses
    # in the annotated sample are intervals, and without this the nearest
    # expressible value is simply wrong rather than approximate.
    per_n: int = Field(default=1, ge=1)

    def check(self, case: "Case") -> Verdict:
        if self.mg is None:
            return None  # a period with no quantity bounds nothing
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
        # The row has to name this analyte, not merely overlap it, and a
        # shorter key is not a looser spelling of a longer one: a case recording
        # Hb 8.2 answered an HbA1c >= 7 clause as satisfied, reading a
        # haemoglobin as a glycated fraction. So the key must equal the analyte
        # after folding, or be more specific than it -- never less. Closest
        # first, because two keys can still both qualify and taking whichever
        # came first made the verdict depend on dict order.
        hits = [(n, v) for n, v in case.lab_values.items() if match.names(n, self.analyte)]
        if not hits:
            return None  # the request names lab values but not this one
        # A tie abstains. Two keys equally close both qualify, and taking either
        # made the verdict depend on the order the client sent its JSON in:
        # `{"Hb": 8.0, "hb": 14.0}` violated a >= 10 clause and the same two
        # reversed satisfied it, on facts that had not changed.
        near = min(abs(len(n) - len(self.analyte)) for n, _ in hits)
        closest = [(n, v) for n, v in hits if abs(len(n) - len(self.analyte)) == near]
        if len(closest) > 1:
            return None
        name, measured = closest[0]
        # A number is not a measurement until its unit is known, which is the
        # same rule `DoseCeiling` applies to a dose with no period. The unit was
        # in the schema, printed in `report`, and never compared: HbA1c 31
        # mmol/mol (5.0 %) satisfied a ">= 7 %" clause, and LDL 100 mg/dl
        # (2.6 mmol/l) satisfied ">= 4.9 mmol/l". Both are the approving
        # direction, because the SI number is the larger one. Abstaining costs
        # precision on the 4 corpus clauses that name a unit and asks the
        # request for the one fact that makes the threshold mean anything.
        if self.unit and not match.same_unit((case.lab_units or {}).get(name), self.unit):
            return None
        return match.OPS[self.op](measured, self.value)

    def absence_is_certain(self, case: "Case") -> bool:
        # The comparison is exact; choosing which row to compare is not. A
        # negated threshold on an analyte the request never measured must not
        # invert into a verdict.
        return False


class AllOf(BaseModel):
    kind: Literal["all_of"] = "all_of"
    # An empty conjunction is vacuously true, so `AllOf(of=[])` evaluated to
    # satisfied: an unconditional approval from a compiler that extracted
    # nothing. Every construction site guards against it and `api.py` guards the
    # top level again, but the type is where it belongs -- a predicate with no
    # conditions in it knows nothing.
    of: list["Node"] = Field(min_length=1)


class AnyOf(BaseModel):
    kind: Literal["any_of"] = "any_of"
    of: list["Node"] = Field(min_length=1)


AnyPredicate = (
    Diagnosis
    | Age
    | Severity
    | PriorTherapy
    | CombinationPartner
    | Monotherapy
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


def branches(node) -> list[list]:
    """Every set of predicates that must hold *together*, one list per branch.

    `predicates` flattens the tree, which is right for "what was asked of this
    text" and wrong for every question about consistency. Two age bands in one
    conjunction cannot both hold; the same two bands in two branches of a
    disjunction are a drug covered for children and for adults. Anything
    reasoning about satisfiability has to ask which of the two it is looking at,
    and until a disjunction could be produced at all, nothing had to.

    A conjunction multiplies its children's branches and a disjunction unions
    them, which is a DNF expansion. `predicates` is still the right walk for
    spans, coverage and the trace.
    """
    if node.kind == "all_of":
        out: list[list] = [[]]
        for child in node.of:
            out = [a + b for a in out for b in branches(child)]
        return out
    if node.kind == "any_of":
        return [b for child in node.of for b in branches(child)]
    return [[node]]


#: ponytail: the expansion above is exponential in nested disjunctions. The
#: corpus's disjunctions are one level and at most a handful of routes per
#: block, so this is a few branches in practice; cap it if a block ever nests.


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
    #: Which compiler produced `entry`. Defaulted rather than required, so an
    #: artifact written before this field still loads; blank means the rules.
    #: The README's caveat is about provenance, so a mixed artifact has to be
    #: able to say per record which half of it a reader is looking at.
    compiler: str = ""


class PriorTherapyRecord(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    name: NonEmptyStr
    outcome: Outcome = "either"
    #: Months since this therapy ended. None where the request does not say,
    #: which is a gap rather than a denial -- a windowed clause then reports
    #: the date as a missing fact instead of guessing which side of the line
    #: the therapy falls on.
    ended_months_ago: float | None = Field(default=None, ge=0)


class Case(BaseModel):
    """A patient case. Every field is optional: absent means the request is
    silent on it, which the evaluator reports as unknown rather than false."""

    # NaN compares False against every bound, so a NaN dose read as `violated`
    # rather than being refused. Reject it at the edge instead.
    model_config = ConfigDict(allow_inf_nan=False)

    age_years: float | None = Field(default=None, ge=0)
    diagnosis: list[NonEmptyStr] | None = None
    severity: NonEmptyStr | None = None
    # Line 1 is the first, so a count below it is not a patient. `_count`
    # derives the number of previous treatments as line - 1, and line 0 made
    # that -1, which satisfied a "nothing came before" bound by being less than
    # none.
    line_of_therapy: int | None = Field(default=None, ge=1)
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
    # The clause side carries `ge=1` because per_n 0 divides by zero in the
    # rate comparison; the case side was left without it, so a request could
    # send per_n 0 and get a 500 out of the evaluator, or per_n -1 and get a
    # negative rate that is at or below every ceiling: 5000 mg against a 60 mg
    # ceiling came back satisfied, with the clause in neither violated nor
    # missing.
    planned_dose_per_n: int = Field(default=1, ge=1)
    # analyte -> measured value. None means the request is silent, which reads
    # as unknown rather than false.
    lab_values: dict[NonEmptyStr, float] | None = None
    # analyte -> the unit it was measured in, keyed the same way. Separate from
    # the values so a request that has only numbers still parses: it was the
    # convention "in the unit the Limitatio states" that let a glycated fraction
    # in mmol/mol satisfy a threshold in per cent. A clause naming a unit now
    # abstains until the request names a matching one, so the convention is a
    # fact the request carries rather than a comment it has to have read.
    lab_units: dict[NonEmptyStr, NonEmptyStr] | None = None
