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

from limitatio_core.schema import Case, Node, Verdict, predicates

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

    def spans(want: Verdict) -> list[str]:
        return [n.span for n, v in trace if v is want and id(n) in predicate_ids]

    # The trace is flat, so a disjunction's losing branch is in it too. Listing
    # it would report a violated clause underneath a satisfied verdict, which
    # reads as a contradiction and is the point where a reader stops trusting
    # the output: a satisfied predicate has nothing outstanding by definition.
    return {
        "verdict": {True: "satisfied", False: "violated", None: "unknown"}[verdict],
        "violated": [] if verdict is True else spans(False),
        "missing": [] if verdict is True else spans(None),
    }
