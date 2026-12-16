"""The comparisons a predicate makes against a case.

Separate from `schema` only to keep the import acyclic: the predicate classes
own their decisions and call in here for the lexical and vocabulary work, while
`evaluate` is left with the Kleene tree walk and nothing kind-specific.
"""

import re

from limitatio_core.atc import default as atc
from limitatio_core.vocab import grades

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
    # The case-is-terser direction needs a floor, or a one-character case value
    # matches almost every German clinical phrase: `diagnosis=["a"]` satisfied
    # 27 of 52 compiled blocks. Three characters rather than four because "ASS"
    # is how these texts write acetylsalicylic acid.
    return any(c in r or (len(r) >= 3 and r in c) for c in con for r in rec)


def names(recorded: str, analyte: str) -> bool:
    """Does this measured row name this analyte?

    Equal after folding and after the same normalisation a drug name gets, so
    "NT-pro BNP" matches "NT-proBNP" and "HbA1c (glykiert)" matches "HbA1c" --
    and nothing else. `contains` matches both directions, which is right for a
    therapy class and wrong for a measurement, in both directions: "Hb" is a
    substring of "HbA1c", so a haemoglobin answered a glycated-fraction clause,
    and "HbA1c" contains "Hb", so a glycated fraction answered a haemoglobin
    threshold in a unit it does not share. Kreatinin/Kreatinin-Clearance,
    LDL/LDL-Cholesterin and T4/fT4 are the same shape. A real synonym belongs
    in a vocabulary, not in a substring test.
    """
    from limitatio_core.atc import fold, variants

    rec = {fold(v) for v in variants(recorded)} - {""}
    ana = {fold(v) for v in variants(analyte)} - {""}
    return bool(rec & ana)


def same_unit(recorded: str | None, required: str) -> bool:
    """Does the request state the unit the Limitatio's threshold is written in?

    Exact after folding out spacing, dots and the micro sign, so "pg/ml" matches
    "pg / mL" and nothing else. Deliberately not a conversion: converting needs a
    dimension table, and a wrong factor yields a confident verdict with a valid
    span attached -- the same failure mode that keeps concept linking out.

    ponytail: no synonym table, so "x10^9/l", "10^9/l" and "G/l" are three units
    here and a case stating one against a clause stating another abstains. The
    upgrade is a `vocab/units.json` keyed the way `severity.json` is.
    """
    if not recorded:
        return False
    def fold(u: str) -> str:
        return re.sub(r"[\s.]", "", u).lower().replace("µ", "u")
    return fold(recorded) == fold(required)


def as_specific(recorded: list[str], concepts: list[str]) -> bool | None:
    """Three-way, because the two directions of a substring match carry
    opposite risk.

    For a therapy a terse case name against a long class name is the designed
    path, and ATC backs it. For a disease it is the hole: a Limitatio
    restricted to "Diabetes mellitus Typ 2" was satisfied by a case recording
    "Diabetes", and a case recording a single character satisfied 27 of 52
    compiled blocks. So a case value that *contains* the required concept is a
    match, one the concept contains is the request being vaguer than the prose
    -- which is a missing fact, not a refusal -- and no overlap is a refusal.
    """
    rec = [r.lower() for r in recorded]
    con = [c.lower() for c in concepts]
    if any(c in r for c in con for r in rec):
        return True
    return None if any(r in c for c in con for r in rec) else False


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


def within(got: str, want: str) -> bool | None:
    """Is a canonical grade inside the required range?

    "NYHA:II" against "NYHA:I-II" is satisfied; against "NYHA:III-IV" it is
    not. Different scales never compare: NYHA II says nothing about ECOG.

    None when either side named a scale and no grade: "NYHA" against "NYHA" is
    two statements that a scale applies, not an agreement about a patient, and
    string equality used to read that as satisfied.
    """
    (gs, _, gg), (ws, _, wg) = got.partition(":"), want.partition(":")
    if gs != ws:
        return False
    if not gg or not wg:
        return None
    order = grades(ws)
    lo, hi = (wg.split("-") + [wg.split("-")[-1]])[:2]
    # Both ends of the case's range, against both ends of the clause's. Taking
    # only `gg.split("-")[0]` threw the patient's upper bound away, so a case
    # recording a span of severity was judged on its mildest end alone:
    # "mittelschwere bis schwere" satisfied a clause limited to "leichte bis
    # mittelschwere", and ECOG 1-3 satisfied ECOG 0-1. That is the same error
    # `vocab.severity` was fixed for on the clause side -- a range that spans
    # the whole scale cannot be violated by anybody -- and it was still open
    # here, on the side where the patient is described.
    glo, ghi = gg.split("-")[0], gg.split("-")[-1]
    try:
        return order.index(lo) <= order.index(glo) and order.index(ghi) <= order.index(hi)
    except ValueError:
        # A grade the scale does not list. Equality is the only safe reading,
        # since an unknown grade has no position to compare.
        return gg == wg


def per_day(mg: float, per: str, n: int) -> float | None:
    """A dose as mg per day, so "600 mg alle zwei Wochen" and "300 mg wöchentlich"
    compare. None when the period has no duration."""
    return mg / (PER_DAYS[per] * n) if per in PER_DAYS else None
