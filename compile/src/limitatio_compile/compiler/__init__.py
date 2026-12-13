"""The interchangeable compilers. Each exposes `compile_block(block) -> Limitatio`
and a `NAME` that lands in the lake as the predicate's provenance.
"""

import json


def _flatten(conds: list) -> list:
    """Unwrap a one-member group and look inside the rest.

    A group of one is `AllOf` with extra steps, and duplicates inside a group
    survived because dedupe only ever saw the group itself.
    """
    out = []
    for c in conds:
        members = getattr(c, "of", None)
        if members is None:
            out.append(c)
        elif len(members) == 1:
            out.append(members[0])
        else:
            out.append(c)
    return out


def dedupe(conds: list) -> list:
    """Drop conditions that repeat a claim already made, keeping the first span.

    Both compilers produce these. The rules fire once on the bolded heading and
    again on the sentence below it; the model restates a clause it has already
    extracted. The span differs, so the claim is identical and the evidence is
    not, which is why the first one wins rather than the shortest.
    """
    seen, out = set(), []
    for c in _flatten(conds):
        key = json.dumps(c.model_dump(exclude={"span"}), sort_keys=True, default=str)
        if key in seen:
            continue
        seen.add(key)
        out.append(c)
    return out
