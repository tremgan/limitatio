"""Build cases from a predicate, for the property tests.

Caveat worth keeping in mind: cases derived from a compiled predicate only
exercise the evaluator. They cannot detect a misparse, because a wrong
predicate yields cases consistent with itself. Testing the compiler needs cases
written by a human from the prose, which live in eval/cases/.
"""

from typing import Any

from limitatio_core.evaluate import contradictions
from limitatio_core.schema import AllOf, Case, PriorTherapyRecord

# condition kind -> the Case field it reads
FIELD = {
    "diagnosis": "diagnosis",
    "age": "age_years",
    "severity": "severity",
    "prior_therapy": "prior_therapies",
    "combination_partner": "combination_partners",
    "monotherapy": "combination_partners",
    "prescriber_specialty": "prescriber_specialty",
    "risk_profile": "risk_profile",
    "dose_ceiling": "planned_dose_mg",
    "lab_value": "lab_values",
}


def _satisfy(cond: Any, data: dict) -> None:
    k = cond.kind
    if k == "diagnosis":
        data.setdefault("diagnosis", []).append(cond.any_of[0])
    elif k == "age":
        lo, hi = cond.min_years, cond.max_years
        data["age_years"] = lo if lo is not None else (hi if hi is not None else 40.0)
    elif k == "severity":
        data["severity"] = cond.level
    elif k == "prior_therapy":
        # The count half reads the line, which is the count plus one.
        if cond.min_count is not None or cond.max_count is not None:
            # Inside the intersection of every bound seen so far, not this
            # condition's own value: each condition used to overwrite the last,
            # so two compatible bounds produced a case satisfying only the
            # second and the property test asserted a True it did not get.
            lo = (cond.min_count or 0) + 1
            hi = cond.max_count + 1 if cond.max_count is not None else None
            val = max(lo, data.get("line_of_therapy") or lo)
            data["line_of_therapy"] = min(val, hi) if hi is not None else val
        if cond.any_of:
            out = "either" if cond.outcome == "either" else cond.outcome
            data.setdefault("prior_therapies", []).append(
                PriorTherapyRecord(name=cond.any_of[0], outcome=out)
            )
    elif k == "combination_partner":
        data.setdefault("combination_partners", []).append(cond.partner)
    elif k == "monotherapy":
        # Satisfied by an explicitly empty list, which is the whole distinction
        # `Case.combination_partners` draws between silent and none.
        data["combination_partners"] = []
    elif k == "prescriber_specialty":
        # Both halves, because both are now evaluated and a clause naming an
        # institution is not satisfied by a specialty alone.
        if cond.any_of:
            data["prescriber_specialty"] = cond.any_of[0]
        if cond.institution:
            data["institution"] = cond.institution
    elif k == "risk_profile":
        data["risk_profile"] = cond.any_of[0]
    elif k == "dose_ceiling":
        data["planned_dose_mg"] = cond.mg
        data["planned_dose_per"] = cond.per
        data["planned_dose_per_n"] = cond.per_n
    elif k == "lab_value":
        inside = {"<": cond.value - 1, "<=": cond.value, ">": cond.value + 1,
                  ">=": cond.value, "==": cond.value}[cond.op]
        data.setdefault("lab_values", {})[cond.analyte] = inside


def _violate(cond: Any, data: dict) -> bool:
    """Make the case contradict this condition. False if it cannot be contradicted."""
    k = cond.kind
    if k == "age":
        if cond.min_years is not None:
            data["age_years"] = cond.min_years - 1
        elif cond.max_years is not None:
            data["age_years"] = cond.max_years + 1
        else:
            return False
    elif k == "dose_ceiling":
        data["planned_dose_mg"] = cond.mg + 1
        data["planned_dose_per"] = cond.per
        data["planned_dose_per_n"] = cond.per_n
    elif k == "lab_value":
        outside = {"<": cond.value, "<=": cond.value + 1, ">": cond.value,
                   ">=": cond.value - 1, "==": cond.value + 1}[cond.op]
        data.setdefault("lab_values", {})[cond.analyte] = outside
    elif k == "prior_therapy":
        if cond.max_count is not None:
            data["line_of_therapy"] = cond.max_count + 2
        elif cond.min_count:
            data["line_of_therapy"] = cond.min_count
        elif cond.any_of:
            data["prior_therapies"] = [PriorTherapyRecord(name="zzz-unrelated")]
        else:
            # min_count 0 with no names: nothing can be fewer than none.
            return False
    elif k == "monotherapy":
        data["combination_partners"] = ["ein anderes Arzneimittel"]
        return True
    elif k in ("diagnosis", "combination_partner"):
        data[FIELD[k]] = ["zzz-unrelated"]
    elif k == "prescriber_specialty":
        data[FIELD[k]] = "zzz-unrelated"
        if cond.institution:
            data["institution"] = "zzz-unrelated"
    elif k in ("severity", "risk_profile"):
        data[FIELD[k]] = "zzz-unrelated"
    else:
        return False
    return True


SCALAR = {"age", "severity", "prescriber_specialty", "risk_profile",
          "dose_ceiling"}  # lab_value is keyed by analyte, so two never collide
# `prior_therapy` is deliberately not scalar: two of them naming different drugs
# are an ordinary conjunction. Only their count bounds can contradict, which is
# what `_counts_agree` checks -- "Erstlinientherapie" and "2L+" in one block
# (Symmetrel, PK Merz, Kisqali) is a real predicate the corpus contains.


def _counts_agree(conds: list) -> bool:
    """Do every prior-therapy count bound in this branch share one value?"""
    lo, hi = 0, 10**6
    for c in conds:
        if c.kind != "prior_therapy" or c.negated:
            continue
        if c.min_count is not None:
            lo = max(lo, c.min_count)
        if c.max_count is not None:
            hi = min(hi, c.max_count)
    return lo <= hi


def satisfiable(conds: list) -> bool:
    """False when two conditions of the same scalar kind disagree, which no single
    case can satisfy. Such branches are excluded from the property test.

    A branch, not a predicate. Two age bands in one conjunction are the Evenity
    failure; the same two bands in two branches of a disjunction are a drug
    covered for children and for adults, and judging the flattened tree
    excluded every routed predicate from the property test without saying so.
    """
    kinds = [x.kind for x in conds if x.kind in SCALAR]
    if len(kinds) != len(set(kinds)):
        return False
    # And ask the real check for the cross-kind shapes, rather than keeping a
    # second approximation of it here. Monotherapy beside a required partner is
    # the one that reaches this: neither kind is scalar, so the duplicate test
    # above passes it, and `_satisfy` would then write one case satisfying both
    # by letting whichever ran last win.
    if contradictions(AllOf(of=list(conds))):
        return False
    if not _counts_agree(conds):
        return False
    # A dose ceiling with no quantity always abstains, so no case satisfies the
    # branch carrying it and the property test has nothing to assert.
    if any(c.kind == "dose_ceiling" and c.mg is None for c in conds):
        return False
    return all(_violate(c, {}) for c in conds if c.negated)


def satisfying(conds: list) -> Case:
    """A negated condition is satisfied by contradicting the clause it negates.
    `_violate` returns False for kinds it cannot contradict, which `satisfiable`
    already filters out of the property test."""
    data: dict = {}
    for cond in conds:
        (_violate if cond.negated else _satisfy)(cond, data)
    return Case(**data)


def ablated(conds: list, idx: int) -> Case:
    """Satisfying case with condition `idx`'s field removed, so it reads as unknown."""
    data: dict = {}
    for cond in conds:
        (_violate if cond.negated else _satisfy)(cond, data)
    target = conds[idx]
    data.pop(FIELD[target.kind], None)
    if target.kind == "prescriber_specialty":
        data.pop("institution", None)  # both halves are evaluated, so both must go
    if target.kind == "prior_therapy":
        data.pop("line_of_therapy", None)  # the count half reads this one
    if target.kind == "dose_ceiling":
        data.pop("planned_dose_per", None)
    return Case(**data)


def violated(conds: list, idx: int) -> Case | None:
    data: dict = {}
    for cond in conds:
        (_violate if cond.negated else _satisfy)(cond, data)
    target = conds[idx]
    if target.negated:
        _satisfy(target, data)  # satisfying the clause is what violates its negation
        return Case(**data)
    if not _violate(target, data):
        return None
    return Case(**data)
