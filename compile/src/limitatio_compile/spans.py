"""Span checks: the precision guard and the label-free recall signal."""

import re

from limitatio_core.schema import Node, conditions


def norm(s: str) -> str:
    """Whitespace-normalise and drop soft hyphens, because the source text wraps
    mid-sentence and a raw substring test fails on correct spans."""
    return re.sub(r"\s+", " ", (s or "").replace("­", "").replace("\xa0", " ")).strip().lower()


def verify(node: Node, text: str) -> list[str]:
    """Return the spans that are NOT verbatim substrings of the source.

    A non-empty result means the compiler invented a condition, and the block's
    compile should be rejected rather than repaired.
    """
    hay = norm(text)
    return [cond.span for cond in conditions(node) if norm(cond.span) not in hay]


# Kinds whose value is quoted from the text rather than inferred from it. "40 mg"
# is read off the page; "Erwachsenen" yields 18 and "Erstlinienbehandlung" yields
# 1, neither of which appears in its span, so those must not be checked here.
QUOTED = {"dose_ceiling": "mg", "lab_value": "value"}


def unsupported(node: Node, _text: str = "") -> list[str]:
    """Conditions whose span does not contain the number they claim to have read.

    Needs no labels. It catches a span like "Die Dosierung" carrying mg=61: the
    span verifies as verbatim, so `verify` passes, and the value is still
    invented.
    """
    bad = []
    for cond in conditions(node):
        field = QUOTED.get(cond.kind)
        if field is None:
            continue
        value = getattr(cond, field)
        digits = re.sub(r"[^0-9]", "", f"{value:g}")
        if digits and digits not in re.sub(r"[^0-9]", "", cond.span):
            bad.append(f"{cond.kind} {value:g} not in {cond.span!r}")
    return bad


def coverage(node: Node, text: str) -> float:
    """Fraction of the source characters claimed by some span.

    Needs no labels. Low coverage means either a dropped condition or
    legitimately non-conditional prose, so rank by this and review by hand.
    It is the only cheap defence against silently dropping a clause, which the
    verbatim check cannot detect.
    """
    hay = norm(text)
    if not hay:
        return 0.0
    claimed = bytearray(len(hay))
    for cond in conditions(node):
        needle = norm(cond.span)
        start = 0
        while needle and (i := hay.find(needle, start)) != -1:
            claimed[i : i + len(needle)] = b"\x01" * len(needle)
            start = i + 1
    return sum(claimed) / len(hay)
