"""Build cases from a predicate, for the property tests.

Caveat worth keeping in mind: cases derived from a compiled predicate only
exercise the evaluator. They cannot detect a misparse, because a wrong
predicate yields cases consistent with itself. Testing the compiler needs cases
written by a human from the prose, which live in eval/cases/.
"""

from typing import Any

from .evaluate import leaves
from .schema import Case, Node, PriorTherapyRecord

# leaf kind -> the Case field it reads
FIELD = {
    "diagnosis": "diagnosis",
    "age": "age_years",
    "severity": "severity",
    "line_of_therapy": "line_of_therapy",
    "prior_therapy": "prior_therapies",
    "combination_partner": "combination_partners",
    "prescriber_specialty": "prescriber_specialty",
    "risk_profile": "risk_profile",
    "dose_ceiling": "planned_dose_mg",
}


def _satisfy(leaf: Any, data: dict) -> None:
    k = leaf.kind
    if k == "diagnosis":
        data.setdefault("diagnosis", []).append(leaf.any_of[0])
    elif k == "age":
        lo, hi = leaf.min_years, leaf.max_years
        data["age_years"] = lo if lo is not None else (hi if hi is not None else 40.0)
    elif k == "severity":
        data["severity"] = leaf.level
    elif k == "line_of_therapy":
        data["line_of_therapy"] = leaf.min_line or leaf.max_line or 1
    elif k == "prior_therapy":
        out = "either" if leaf.outcome == "either" else leaf.outcome
        data.setdefault("prior_therapies", []).append(
            PriorTherapyRecord(name=leaf.any_of[0], outcome=out)
        )
    elif k == "combination_partner":
        data.setdefault("combination_partners", []).append(leaf.partner)
    elif k == "prescriber_specialty":
        data["prescriber_specialty"] = leaf.any_of[0]
    elif k == "risk_profile":
        data["risk_profile"] = leaf.any_of[0]
    elif k == "dose_ceiling":
        data["planned_dose_mg"] = leaf.mg
        data["planned_dose_per"] = leaf.per


def _violate(leaf: Any, data: dict) -> bool:
    """Make the case contradict this leaf. False if it cannot be contradicted."""
    k = leaf.kind
    if k == "age":
        if leaf.min_years is not None:
            data["age_years"] = leaf.min_years - 1
        elif leaf.max_years is not None:
            data["age_years"] = leaf.max_years + 1
        else:
            return False
    elif k == "line_of_therapy":
        if leaf.min_line is not None and leaf.min_line > 1:
            data["line_of_therapy"] = leaf.min_line - 1
        elif leaf.max_line is not None:
            data["line_of_therapy"] = leaf.max_line + 1
        else:
            return False
    elif k == "dose_ceiling":
        data["planned_dose_mg"] = leaf.mg + 1
        data["planned_dose_per"] = leaf.per
    elif k == "prior_therapy":
        data["prior_therapies"] = [PriorTherapyRecord(name="zzz-unrelated")]
    elif k in ("diagnosis", "combination_partner"):
        data[FIELD[k]] = ["zzz-unrelated"]
    elif k in ("severity", "prescriber_specialty", "risk_profile"):
        data[FIELD[k]] = "zzz-unrelated"
    else:
        return False
    return True


SCALAR = {"age", "severity", "line_of_therapy", "prescriber_specialty", "risk_profile",
          "dose_ceiling"}


def satisfiable(node: Node) -> bool:
    """False when two leaves of the same scalar kind disagree, which no single
    case can satisfy. Such predicates are excluded from the property test."""
    kinds = [x.kind for x in leaves(node) if x.kind in SCALAR]
    return len(kinds) == len(set(kinds))


def satisfying(node: Node) -> Case:
    data: dict = {}
    for leaf in leaves(node):
        _satisfy(leaf, data)
    return Case(**data)


def ablated(node: Node, idx: int) -> Case:
    """Satisfying case with leaf `idx`'s field removed, so it reads as unknown."""
    data: dict = {}
    for leaf in leaves(node):
        _satisfy(leaf, data)
    target = leaves(node)[idx]
    data.pop(FIELD[target.kind], None)
    if target.kind == "dose_ceiling":
        data.pop("planned_dose_per", None)
    return Case(**data)


def violated(node: Node, idx: int) -> Case | None:
    data: dict = {}
    for leaf in leaves(node):
        _satisfy(leaf, data)
    if not _violate(leaves(node)[idx], data):
        return None
    return Case(**data)
