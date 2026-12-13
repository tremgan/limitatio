"""Kleene three-valued evaluation of a compiled predicate against a case.

True  = the case satisfies the clause
False = the case violates it
None  = the case is silent, so the request is incomplete on this point

None is the useful answer: Art. 71d para 3 only starts the insurer's two-week
clock once a request is complete, so the missing facts are the product.
"""

from typing import Any

from limitatio_core.atc import default as atc
from limitatio_core.schema import Case, Node, conditions
from limitatio_core.vocab import severity as canon_severity
from limitatio_core.vocab import specialty as canon_specialty

Verdict = bool | None
Trace = list[tuple[Any, Verdict]]


def _contains(recorded: list[str], concepts: list[str]) -> bool:
    """Substring match in both directions, because which side is more verbose
    varies: a case may record "metastasiertes Nierenzellkarzinom" against a
    terse concept, or a terse "Nivolumab" against the Limitatio's much longer
    "zielgerichteter Therapie gegen VEGF (vaskularer endothelialer ...)".

    ponytail: lexical only, and it cannot connect "Sunitinib" to "zielgerichtete
    Therapie gegen VEGF" because they share no characters. That is the concept
    linking gap, and it is the next real piece of work, not a regex tweak.
    """
    rec = [r.lower() for r in recorded]
    con = [c.lower() for c in concepts]
    return any(c in r or r in c for c in con for r in rec)


# Kinds whose case field is a list of free-text concepts. A miss against one of
# these is not evidence of absence: the list may be incomplete, and _contains is
# lexical, so "Pembrolizumab" does not match "Checkpoint-Inhibitoren".
LIST_CONCEPT = {"diagnosis", "prior_therapy", "combination_partner"}
# Periods a dose can be normalised against. "administration" has no duration,
# so a per-administration ceiling is only comparable to another one.
PER_DAYS = {"day": 1.0, "week": 7.0, "month": 30.0}
OPS = {"<": lambda a, b: a < b, "<=": lambda a, b: a <= b,
       ">": lambda a, b: a > b, ">=": lambda a, b: a >= b,
       "==": lambda a, b: a == b}
LIST_FIELD = {
    "diagnosis": "diagnosis",
    "prior_therapy": "prior_therapies",
    "combination_partner": "combination_partners",
}


def _certainly_absent(node: Any, case: Case) -> bool:
    """Whether a False verdict means the thing is really not there.

    For a scalar the comparison settles it. For a list of concepts only an
    explicitly empty list does, because a non-empty one may simply name the drug
    by a term the lexical match cannot connect to the Limitatio's class name.

    ponytail: this is the conservative half of concept linking. The real fix is
    the ATC tree from pull.fetch_filters(), which turns "Checkpoint-Inhibitoren"
    into L01FF and makes membership a prefix test.
    """
    if node.kind not in LIST_CONCEPT:
        return True
    return getattr(case, LIST_FIELD[node.kind]) == []


def _per_day(mg: float, per: str, n: int) -> float | None:
    """A dose as mg per day, so "600 mg alle zwei Wochen" and "300 mg wöchentlich"
    compare. None when the period has no duration."""
    return mg / (PER_DAYS[per] * n) if per in PER_DAYS else None


# Kinds whose concepts are drugs, so ATC can decide membership. A diagnosis or
# a specialty is not in the drug vocabulary and gains nothing from it.
DRUG_KINDS = {"prior_therapy", "combination_partner"}


def _by_code(recorded: list[str], concepts: list[str]) -> bool:
    """Does the vocabulary place any recorded drug inside any of these classes?

    Only ever adds a match. It would be tempting to return unknown when the
    vocabulary cannot resolve a pair, but for a positive requirement a lexical
    miss meaning "has not had it" is the safe reading: it refuses rather than
    approves. The dangerous direction is negation, and `_certainly_absent`
    already guards that. Withholding here only made the evaluator abstain on
    cases it was getting right.
    """
    v = atc()
    return v is not None and any(
        v.covers(c, r) is True for c in concepts for r in recorded
    )


def _within(got: str, want: str) -> bool:
    """Is a canonical grade inside the required range?

    "NYHA:II" against "NYHA:I-II" is satisfied; against "NYHA:III-IV" it is
    not. Different scales never compare: NYHA II says nothing about ECOG.
    """
    (gs, _, gg), (ws, _, wg) = got.partition(":"), want.partition(":")
    if gs != ws:
        return False
    order = ["0", "1", "2", "3", "4", "5", "A", "B", "C", "I", "II", "III", "IV", "V"]
    lo, hi = (wg.split("-") + [wg.split("-")[-1]])[:2]
    try:
        return order.index(lo) <= order.index(gg.split("-")[0]) <= order.index(hi)
    except ValueError:
        return gg == wg


def _leaf(node: Any, case: Case) -> Verdict:
    k = node.kind
    if k == "diagnosis":
        return None if case.diagnosis is None else _contains(case.diagnosis, node.any_of)
    if k == "age":
        if case.age_years is None:
            return None
        if node.min_years is not None and case.age_years < node.min_years:
            return False
        return not (node.max_years is not None and case.age_years > node.max_years)
    if k == "severity":
        if case.severity is None:
            return None
        # "NYHA III und IV" and "NYHA-Klasse III-IV" are the same requirement
        # written two ways; a substring test says they are not.
        want, got = canon_severity(node.level), canon_severity(case.severity)
        if want and got:
            return _within(got, want)
        return node.level.lower() in case.severity.lower()
    if k == "line_of_therapy":
        if case.line_of_therapy is None:
            return None
        if node.min_line is not None and case.line_of_therapy < node.min_line:
            return False
        return not (node.max_line is not None and case.line_of_therapy > node.max_line)
    if k == "prior_therapy":
        if case.prior_therapies is None:
            return None
        usable = [
            p for p in case.prior_therapies
            if node.outcome in ("either", p.outcome) or p.outcome == "either"
        ]
        if any(_contains([p.name], node.any_of) for p in usable):
            return True
        return _by_code([p.name for p in usable], node.any_of)
    if k == "combination_partner":
        if case.combination_partners is None:
            return None
        if _contains(case.combination_partners, [node.partner]):
            return True
        return _by_code(case.combination_partners, [node.partner])
    if k == "prescriber_specialty":
        if case.prescriber_specialty is None:
            return None
        want = {t for v in node.any_of for t in canon_specialty(v)}
        got = set(canon_specialty(case.prescriber_specialty))
        if want and got:
            return bool(want & got)
        return _contains([case.prescriber_specialty], node.any_of)
    if k == "risk_profile":
        return None if case.risk_profile is None else _contains([case.risk_profile], node.any_of)
    if k == "dose_ceiling":
        if case.planned_dose_mg is None:
            return None
        per = case.planned_dose_per or node.per
        rate, limit = _per_day(case.planned_dose_mg, per, case.planned_dose_per_n), _per_day(
            node.mg, node.per, node.per_n
        )
        if rate is not None and limit is not None:
            return rate <= limit
        # One side is per-administration: only comparable to the same period.
        if per != node.per or case.planned_dose_per_n != node.per_n:
            return None
        return case.planned_dose_mg <= node.mg
    if k == "lab_value":
        if case.lab_values is None:
            return None
        for name, measured in case.lab_values.items():
            if _contains([name], [node.analyte]):
                return OPS[node.op](measured, node.value)
        return None  # the request names lab values but not this one
    raise ValueError(f"unknown condition kind {k!r}")


def evaluate(node: Node, case: Case, trace: Trace | None = None) -> Verdict:
    trace = [] if trace is None else trace
    if node.kind in ("all_of", "any_of"):
        kids = [evaluate(c, case, trace) for c in node.of]
        if node.kind == "all_of":
            v = False if False in kids else (None if None in kids else True)
        else:
            v = True if True in kids else (None if None in kids else False)
    else:
        v = _leaf(node, case)
        if node.negated and v is not None:
            # Kleene: not-unknown is unknown. And a lexical miss is not proof of
            # absence, so under negation it becomes unknown too, which puts the
            # clause in `missing` rather than silently passing.
            v = not v if (v is True or _certainly_absent(node, case)) else None
    trace.append((node, v))
    return v


def report(node: Node, case: Case) -> dict:
    """Verdict plus the two lists a physician actually needs."""
    trace: Trace = []
    verdict = evaluate(node, case, trace)
    condition_ids = {id(x) for x in conditions(node)}
    return {
        "verdict": {True: "satisfied", False: "violated", None: "unknown"}[verdict],
        "violated": [n.span for n, v in trace if v is False and id(n) in condition_ids],
        "missing": [n.span for n, v in trace if v is None and id(n) in condition_ids],
    }
