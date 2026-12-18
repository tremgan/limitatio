"""Kleene three-valued evaluation of a compiled predicate against a case.

True  = the case satisfies the clause
False = the case violates it
None  = the case is silent, so the request is incomplete on this point

None is the useful answer: Art. 71d para 3 only starts the insurer's two-week
clock once a request is complete, so the missing facts are the product.

Nothing here is kind-specific. Each predicate decides itself, in `schema`,
next to the fields it reads; this walks the tree and keeps the trace.
"""

from typing import Any

from limitatio_core.schema import Case, Node, Verdict, branches, predicates

Trace = list[tuple[Any, Verdict]]


def evaluate(node: Node, case: Case, trace: Trace | None = None) -> Verdict:
    trace = [] if trace is None else trace
    if node.kind in ("all_of", "any_of"):
        kids = [evaluate(c, case, trace) for c in node.of]
        if node.kind == "all_of":
            v = False if False in kids else (None if None in kids else True)
        else:
            v = True if True in kids else (None if None in kids else False)
    else:
        v = node.check(case)
        if node.negated and v is not None:
            # Kleene: not-unknown is unknown. And a lexical miss is not proof of
            # absence, so under negation it becomes unknown too, which puts the
            # clause in `missing` rather than silently passing.
            v = not v if (v is True or node.absence_is_certain(case)) else None
    trace.append((node, v))
    return v


def report(node: Node, case: Case) -> dict:
    """Verdict plus the two lists a physician actually needs."""
    trace: Trace = []
    verdict = evaluate(node, case, trace)
    predicate_ids = {id(x) for x in predicates(node)}

    def spans(want: Verdict) -> list[dict]:
        """The clause and the kind that read it.

        The kind travels with the span because a reader needs to know *what*
        was being asked of the sentence, not only that it failed, and because
        the figure in the README tints each kind its own colour -- the page and
        the documentation are then one visual language rather than two.
        """
        return [{"span": n.span, "kind": n.kind}
                for n, v in trace if v is want and id(n) in predicate_ids]

    # The trace is flat, so a disjunction's losing branch is in it too. Listing
    # it would report a violated clause underneath a satisfied verdict, which
    # reads as a contradiction and is the point where a reader stops trusting
    # the output: a satisfied predicate has nothing outstanding by definition.
    return {
        "verdict": {True: "satisfied", False: "violated", None: "unknown"}[verdict],
        "violated": [] if verdict is True else spans(False),
        "missing": [] if verdict is True else spans(None),
        # Every compiled condition, failing or not, each with its own verdict.
        # The two lists above answer "why not"; this answers "what was asked of
        # this text at all", which is the question a reader has before they
        # trust either -- and it is what the figure in the README shows.
        "conditions": [
            {"span": n.span, "kind": n.kind, "negated": n.negated,
             "verdict": {True: "satisfied", False: "violated", None: "unknown"}[v],
             # What the kind decoded the sentence *to*, which is the half a
             # reader cannot get from the span: "ab 18 Jahren" and "Erwachsenen"
             # are the same claim and "erwachsenen Patienten bis 75" is not.
             "fields": {k: f for k, f in n.model_dump().items()
                        if k not in ("span", "kind", "negated") and f not in (None, [], "")}}
            for n, v in trace if id(n) in predicate_ids
        ],
    }


# Kinds the case answers with a single value, so two clauses of that kind have
# to be satisfied by one string. The candidates are the values the clauses
# themselves name: if none of those works, nothing a request could send will.
_ONE_VALUE = {
    "severity": ("severity", lambda c: [c.level]),
    "prescriber_specialty": ("prescriber_specialty", lambda c: list(c.any_of)),
    "risk_profile": ("risk_profile", lambda c: list(c.any_of)),
}


def contradictions(node: Node) -> list[str]:
    """Why no patient can satisfy this predicate, if that is the case.

    A disjunction in the prose that came out as two ANDed clauses refuses
    everybody: Evenity and Tymlos each required one prescriber to hold two
    federal titles at once, because "Facharzt für Endokrinologie oder
    Rheumatologie" became two conditions against a case field that holds one
    string. Nothing in the pipeline noticed -- a predicate that refuses every
    request looks exactly like a strict one.

    Asked per branch, and only a predicate whose *every* branch is impossible
    refuses everybody. A drug covered for children and, separately, for adults
    has two age bands that cannot both hold, and flattening the tree made that
    read as the Evenity failure. So this walks `branches`, not `predicates`:
    the whole point of the disjunction is that the branches are alternatives.

    Decidable per kind and deliberately partial: it proves a contradiction, it
    does not prove satisfiability. Cross-kind interactions and the concept
    vocabularies are out of its reach, so an empty list means "none of the
    shapes below", not "someone can qualify".
    """
    per_branch = [_impossible(b) for b in branches(node)]
    if not per_branch or not all(per_branch):
        return []
    if len(per_branch) == 1:
        return per_branch[0]
    return ["every branch refuses every patient: "
            + "; ".join(f"[{i + 1}] {', '.join(w)}" for i, w in enumerate(per_branch))]


def _impossible(leaves: list) -> list[str]:
    """Why this one conjunction cannot be satisfied, if it cannot."""
    out = []

    bounds = [
        ("age", "min_years", "max_years", "age bands"),
        ("prior_therapy", "min_count", "max_count", "therapy counts"),
    ]
    for kind, lo_f, hi_f, label in bounds:
        cs = [c for c in leaves if c.kind == kind and not c.negated]
        los = [getattr(c, lo_f) for c in cs if getattr(c, lo_f) is not None]
        his = [getattr(c, hi_f) for c in cs if getattr(c, hi_f) is not None]
        if los and his and max(los) > min(his):
            out.append(f"{label} require at least {max(los)} and at most {min(his)}")

    # "alone" and "together with X" in one conjunction refuses every patient,
    # and it is a shape a compiler reaches easily: a block that offers
    # monotherapy *or* a combination states both in the same prose, so
    # flattening it lands both in one branch.
    if (any(c.kind == "monotherapy" and not c.negated for c in leaves)
            and any(c.kind == "combination_partner" and not c.negated for c in leaves)):
        out.append("monotherapy and a required combination partner cannot both hold")

    for kind, (field, values) in _ONE_VALUE.items():
        cs = [c for c in leaves if c.kind == kind and not c.negated and values(c)]
        if len(cs) < 2:
            continue
        cands = {v for c in cs for v in values(c)}
        if not any(all(c.check(Case(**{field: v})) is True for c in cs) for v in cands):
            out.append(f"{kind}: no single value satisfies {[values(c) for c in cs]}")
    return out
