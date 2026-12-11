"""Kleene three-valued evaluation of a compiled predicate against a case.

True  = the case satisfies the clause
False = the case violates it
None  = the case is silent, so the request is incomplete on this point

None is the useful answer: Art. 71d para 3 only starts the insurer's two-week
clock once a request is complete, so the missing facts are the product.
"""

from typing import Any

from .schema import Case, Node

Verdict = bool | None
Trace = list[tuple[Any, Verdict]]


def _contains(haystack: list[str], needles: list[str]) -> bool:
    low = [h.lower() for h in haystack]
    return any(n.lower() in h for n in needles for h in low)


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
        return None if case.severity is None else node.level.lower() in case.severity.lower()
    if k == "line_of_therapy":
        if case.line_of_therapy is None:
            return None
        if node.min_line is not None and case.line_of_therapy < node.min_line:
            return False
        return not (node.max_line is not None and case.line_of_therapy > node.max_line)
    if k == "prior_therapy":
        if case.prior_therapies is None:
            return None
        for p in case.prior_therapies:
            if not _contains([p.name], node.any_of):
                continue
            if node.outcome in ("either", p.outcome) or p.outcome == "either":
                return True
        return False
    if k == "combination_partner":
        if case.combination_partners is None:
            return None
        return _contains(case.combination_partners, [node.partner])
    if k == "prescriber_specialty":
        if case.prescriber_specialty is None:
            return None
        return _contains([case.prescriber_specialty], node.any_of)
    if k == "risk_profile":
        return None if case.risk_profile is None else _contains([case.risk_profile], node.any_of)
    if k == "dose_ceiling":
        if case.planned_dose_mg is None:
            return None
        if case.planned_dose_per is not None and case.planned_dose_per != node.per:
            return None  # ponytail: no unit conversion; per-period mismatch is unknown
        return case.planned_dose_mg <= node.mg
    raise ValueError(f"unknown leaf kind {k!r}")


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
    trace.append((node, v))
    return v


def leaves(node: Node) -> list[Any]:
    if node.kind in ("all_of", "any_of"):
        return [x for c in node.of for x in leaves(c)]
    return [node]


def report(node: Node, case: Case) -> dict:
    """Verdict plus the two lists a physician actually needs."""
    trace: Trace = []
    verdict = evaluate(node, case, trace)
    leaf_ids = {id(x) for x in leaves(node)}
    return {
        "verdict": {True: "satisfied", False: "violated", None: "unknown"}[verdict],
        "violated": [n.span for n, v in trace if v is False and id(n) in leaf_ids],
        "missing": [n.span for n, v in trace if v is None and id(n) in leaf_ids],
    }
