"""The comparisons a predicate makes against a case.

Separate from `schema` only to keep the import acyclic: the predicate classes
own their decisions and call in here for the lexical and vocabulary work, while
`evaluate` is left with the Kleene tree walk and nothing kind-specific.
"""

from limitatio_core.atc import default as atc

OPS = {"<": lambda a, b: a < b, "<=": lambda a, b: a <= b,
       ">": lambda a, b: a > b, ">=": lambda a, b: a >= b,
       "==": lambda a, b: a == b}
# Periods a dose can be normalised against. "administration" has no duration,
# so a per-administration ceiling is only comparable to another one.
PER_DAYS = {"day": 1.0, "week": 7.0, "month": 30.0}


def contains(recorded: list[str], concepts: list[str]) -> bool:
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


def by_code(recorded: list[str], concepts: list[str]) -> bool:
    """Does the vocabulary place any recorded drug inside any of these classes?

    Only ever adds a match. It would be tempting to return unknown when the
    vocabulary cannot resolve a pair, but for a positive requirement a lexical
    miss meaning "has not had it" is the safe reading: it refuses rather than
    approves. The dangerous direction is negation, and `absence_is_certain`
    already guards that. Withholding here only made the evaluator abstain on
    cases it was getting right.
    """
    v = atc()
    return v is not None and any(
        v.covers(c, r) is True for c in concepts for r in recorded
    )


def within(got: str, want: str) -> bool:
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


def per_day(mg: float, per: str, n: int) -> float | None:
    """A dose as mg per day, so "600 mg alle zwei Wochen" and "300 mg wöchentlich"
    compare. None when the period has no duration."""
    return mg / (PER_DAYS[per] * n) if per in PER_DAYS else None
