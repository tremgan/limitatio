"""Span checks: the precision guard and the label-free recall signal."""

import re

from limitatio_core.schema import Node, predicates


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
    return [cond.span for cond in predicates(node) if norm(cond.span) not in hay]


# Kinds whose value is quoted from the text rather than inferred from it. "40 mg"
# is read off the page; "Erwachsenen" yields 18 and "Erstlinienbehandlung" yields
# 1, neither of which appears in its span, so those must not be checked here.
QUOTED = {"dose_ceiling": "mg", "lab_value": "value"}

# There is deliberately no check that a decoded concept appears in its own
# span. Tried and reverted: it rejected 4 of 144 annotated conditions, every
# one of them correct normalisation -- "cHL" annotated as "klassisches
# Hodgkin-Lymphom", "Stadien III-IV" as "Stadium III-IV". `any_of` exists so
# the surface form and the concept can differ, so requiring lexical support
# makes normalisation illegal. The values that need catching ("any", "two or
# more", "Fachärzte") are prompt vocabulary leaking into data, which is a
# vocabulary problem, not a span problem.

# A span made only of these says nothing. Under pointing they appear as whole
# spans, because a wrong index lands on the connective between two clauses and
# the result is still verbatim.
EMPTY = re.compile(r"^[\s\W]*(und|oder|bzw|sowie|resp|i\.e\.|z\.b\.|[ivx]+)?[\s\W]*$", re.IGNORECASE)


def unsupported(node: Node, _text: str = "") -> list[str]:
    """Conditions whose span does not contain the number they claim to have read.

    Needs no labels. It catches a span like "Die Dosierung" carrying mg=61: the
    span verifies as verbatim, so `verify` passes, and the value is still
    invented.
    """
    bad = []
    for cond in predicates(node):
        field = QUOTED.get(cond.kind)
        if field is None:
            continue
        value = getattr(cond, field)
        if value is None:
            continue  # nothing claimed, nothing to support
        if not _quotes(cond.span, value):
            bad.append(f"{cond.kind} {value:g} not in {cond.span!r}")
    return bad


def vacuous(node: Node, _text: str = "") -> list[str]:
    """Conditions whose span carries no content.

    `verify` cannot catch these and under pointing it never can: a span sliced
    out of the source is verbatim by construction, so a mis-aimed index yields
    "UND" and passes every check that asks whether the text is real.
    """
    return [
        f"{c.kind} cites nothing: {c.span!r}"
        for c in predicates(node)
        if EMPTY.match(c.span)
    ]


def _quotes(span: str, value: float) -> bool:
    """Does the span actually contain this number, as a number?

    Stripping every non-digit from both sides and testing for a substring was
    far too weak: value 1 against the span "N18.1 - N18.4" becomes "1" in
    "181184", which passes. Any single-digit value passed against any span
    carrying numbers. The number has to stand on its own, and the SL writes
    decimals with a comma.
    """
    if not re.search(r"\d", span):
        return False
    for form in {f"{value:g}", f"{value:g}".replace(".", ",")}:
        if re.search(rf"(?<![\d.,]){re.escape(form)}(?![\d])", span):
            return True
    return False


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
    for cond in predicates(node):
        needle = norm(cond.span)
        start = 0
        while needle and (i := hay.find(needle, start)) != -1:
            claimed[i : i + len(needle)] = b"\x01" * len(needle)
            start = i + 1
    return sum(claimed) / len(hay)
