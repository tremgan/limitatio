"""What every compiler's conditions pass through before they become a predicate.

Six transforms over a flat list, and the order is load-bearing:
`split_partners` before `negate`, so a negation cue scopes over each partner it
was split into rather than over the whole run; `graded` and `named_therapy`
before `dedupe`, so a value the vocabulary drops cannot survive as the
near-duplicate that beat the one it was deduped against. `chain` states that
order once -- it was written out by hand at three call sites, which is three
places for it to drift.

Each transform that discards something counts it in `drops()`, because a
tightened value space otherwise leaves no trace at all and reads as free: the
span rejection used to be the only visible cost of a compile losing a
condition.
"""

import json
import re

# German negation cues that scope over a following noun phrase. `nicht` is
# deliberately absent: it occurs in 14 per cent of condition segments, almost
# always modifying an adjective ("nicht genügend wirksam", which is an outcome,
# not a negation) or welded into a disease name ("nicht-kleinzelliges
# Bronchialkarzinom"), so it carries no usable signal at this granularity.
NEG_CUE = re.compile(r"\bkein\w*\b|\bohne\b|\bweder\b", re.IGNORECASE)
# "mit oder ohne sekundäre Generalisierung" marks the feature as irrelevant,
# not forbidden, and the construction appears in 217 condition segments. Left
# in, it negated a Keppra diagnosis and turned a correct `violated` into
# `unknown` -- which F1 barely noticed and the case set caught.
INDIFFERENT = re.compile(r"\bmit\s*(?:oder|und|/)\s*ohne\b", re.IGNORECASE)


def _concepts(c) -> list[str]:
    """The words the condition is about, whatever kind it is. Kinds whose claim
    is numeric -- an age bound, a dose ceiling, a line of therapy -- have none,
    and are left alone: "nicht älter als 18" is a `max_years`, not a negation."""
    d = json.loads(c.model_dump_json()) if hasattr(c, "model_dump_json") else dict(c)
    vals = list(d.get("any_of") or [])
    vals += [d[k] for k in ("partner", "level", "analyte") if isinstance(d.get(k), str)]
    return [v for v in vals if isinstance(v, str) and v]


def negate(conds: list) -> list:
    """Set the negation flag from the span, for both compilers.

    Neither compiler sets it: on the annotated set the model marked one of
    eight, and all five disagreements were in the direction that matters --
    the text forbids a prior therapy, the predicate ends up requiring it, and
    a case that should be refused is approved.

    A cue alone is not enough. `kein` negates whatever noun follows it, which
    is often not the condition's own concept:

        "In Kombination mit folgenden Therapieoptionen, wenn mit diesen
         Behandlungen keine ausreichende Kontrolle erreicht wird"

    there it negates the control achieved, not the combination partner, and
    flipping that condition would forbid a therapy the text requires. German
    negation precedes what it scopes over, so the cue has to appear before the
    concept it would negate. That separates every true case from every false
    one on the annotated set, and leaves the numeric kinds untouched.
    """
    for c in conds:
        # a group has no span of its own; the flag belongs to its members
        if (members := getattr(c, "of", None)) is not None:
            negate(members)
            continue
        if getattr(c, "negated", False) or not getattr(c, "span", ""):
            continue
        span = INDIFFERENT.sub(" ", c.span)
        cue = NEG_CUE.search(span)
        if not cue:
            continue
        low = span.lower()
        at = [i for i in (low.find(v.lower()) for v in _concepts(c)) if i >= 0]
        if at and cue.start() < min(at):
            c.negated = True
    return conds


# "Melphalan und Prednison" is two required partners, "CVP oder CHOP" is a
# choice between two, and `partner` holds one name. Both the rules and the
# model resolved that by putting the whole phrase in the field, where it
# matches no drug the case can carry; the annotator resolved it by keeping the
# first name and dropping the rest. Splitting on the conjunction the text
# actually used is the only reading that is not a guess.
# The comma branch has to come last, or "A, B, und C" splits into "A", "B",
# "und C" -- the comma matches before the conjunction it introduces.
_CONJ = re.compile(r"\s*,?\s*\bund\s*/\s*oder\b\s*|\s*,?\s*\bund\b\s*|\s*,?\s*\boder\b\s*|\s*,\s*", re.IGNORECASE)
_ANY = re.compile(r"\boder\b", re.IGNORECASE)


def split_partners(conds: list) -> list:
    """One `combination_partner` per partner, joined the way the text joins them.

    `und` leaves them side by side in the enclosing AllOf, because that is
    already a conjunction. `oder` and `und/oder` build an AnyOf, which is a
    decision taken from the conjunction in the prose rather than from the
    model -- the same reason the structure parser reads the tree off the
    layout instead of asking.
    """
    from limitatio_core.schema import AnyOf

    out = []
    for c in conds:
        name = getattr(c, "partner", None)
        if not name or not _CONJ.search(name):
            out.append(c)
            continue
        parts = [p.strip() for p in _CONJ.split(name) if p.strip()]
        if len(parts) < 2:
            out.append(c)
            continue
        split = [c.model_copy(update={"partner": p}) for p in parts]
        if _ANY.search(name):
            out.append(AnyOf(of=split))
        else:
            out += split
    return out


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


# What the vocabulary filters removed, by filter. A span rejection is counted
# in `main.compile_all`'s stats and gates CI; these were not counted anywhere,
# so tightening a value space looked free. Module-level for the same reason
# `llm.TRUNCATED` is: the filters sit inside a chain with no return channel.
DROPPED: dict[str, int] = {}


def drops() -> dict[str, int]:
    return dict(DROPPED)


def reset_drops() -> None:
    DROPPED.clear()


def _dropped(by: str, n: int = 1) -> None:
    if n:
        DROPPED[by] = DROPPED.get(by, 0) + n


def _into_groups(fn, conds: list) -> list:
    """Apply a filter inside a group as well as beside it.

    `negate` walks into `of` and the value-space filters did not, so a junk
    `severity` or a non-therapy `prior_therapy` that the structure parser put
    in an `AnyOf` escaped the vocabulary entirely. A group left empty by the
    filter is dropped with it.
    """
    out = []
    for c in conds:
        if (members := getattr(c, "of", None)) is None:
            out.append(c)
            continue
        kept = fn(members)
        if not kept:
            continue
        # A copy, because a filter that used to only select now rewrites the
        # caller's models, and a group of one is `AllOf` with extra steps --
        # `dedupe`'s unwrapping has already run by the time a filter empties it.
        out.append(kept[0] if len(kept) == 1 else c.model_copy(update={"of": kept}))
    return out


def graded(conds: list) -> list:
    """Drop a `severity` whose level names no grade the published scales know.

    `severity` means a stated stage or grade, and its value space is closed by
    the scales in `vocab`. Left open it becomes the kind the model reaches for
    when it wants to say something the schema has no room for: taking
    `diagnosis` out of the clause pass sent the disease straight into it, and
    17 severities came back carrying `multiplem Myelom`, `metastasiert`,
    `HR-positiv` and `rezidiviert oder refraktär` -- none of them a grade, none
    of them matching an annotated condition. All five annotated severities pass
    this filter and 15 of the 17 do not, so the vocabulary separates them
    cleanly. The rules emitted none at all, so nothing they produced changed.

    A vocabulary rather than a prompt rule, for the reason the closed value
    spaces exist: an instruction competes with the span, and a value the
    grammar cannot carry costs the model nothing.
    """
    from limitatio_core.vocab import severity as canon

    def keep(items: list) -> list:
        inner = _into_groups(keep, items)
        out = [c for c in inner
               if getattr(c, "kind", None) != "severity" or canon(getattr(c, "level", "") or "")]
        _dropped("graded", len(inner) - len(out))
        return out

    return keep(conds)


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


def named_therapy(conds: list) -> list:
    """Drop a `prior_therapy` whose named concepts are not therapies.

    The counterpart of `graded`, for the kind with the widest open value space.
    `any_of` is free text, so any sentence about treatment history fits it, and
    over three runs it produced 108 predictions that touched no annotated
    condition against 15 annotated: outcome fragments (`unzulänglich`, `nicht
    vertragen wurde`), response definitions (`full responders`), the enum's own
    values (`failed`, `intolerant`), and the organs out of Soliris's transplant
    exclusion (`Knochenmark`, `Leber`, `Lunge`, `Herz`). None of them is a drug
    and none of them was a linking failure: the field accepted them because
    nothing said it could not.

    Two asymmetries, both deliberate. A negated condition is never dropped,
    because losing an exclusion is a silent approval while keeping an
    unresolvable one costs an `unknown` -- the same trade `_certainly_absent`
    makes at evaluation time. And a count bound survives on its own, because
    "mindestens zwei Therapien" names no drug and still states a requirement.

    Without a vocabulary this does nothing rather than dropping everything: the
    guard is only as good as the index behind it, and an absent index would
    otherwise delete every therapy in the corpus.
    """
    from limitatio_core.atc import default as atc

    v = atc()
    if v is None:
        return conds
    out = []
    for c in _into_groups(lambda items: named_therapy(items), conds):
        names = getattr(c, "any_of", None) if getattr(c, "kind", None) == "prior_therapy" else None
        if not names or c.negated:
            out.append(c)
            continue
        kept = [x for x in names if v.known(x)]
        if kept:
            if len(kept) != len(names):
                _dropped("named_therapy_narrowed")
                c = c.model_copy(update={"any_of": kept})
            out.append(c)
        elif c.min_count is not None or c.max_count is not None:
            # The names were not therapies, but the count still is a claim.
            _dropped("named_therapy_narrowed")
            out.append(c.model_copy(update={"any_of": []}))
        else:
            _dropped("named_therapy")
    return out


def one_prescriber(conds: list) -> list:
    """Collapse the specialty clauses into the disjunction the prose states.

    `Case.prescriber_specialty` holds one title, so two ANDed specialty clauses
    cannot both hold and the block refuses every request -- which looks exactly
    like a strict block. Evenity and Tymlos were the measured pair, and their
    prose is a list: "einem Facharzt für Endokrinologie oder - einem Facharzt
    für Rheumatologie oder -". The bullets put each title in its own segment, so
    the splitter produced one clause each and the chain conjoined them.

    `any_of` is already the disjunction, so the titles belong in one clause.
    Only clauses that name a title are merged: an institution restriction is a
    second, genuinely conjunctive requirement -- Soliris asks for a specialist
    *and* a university centre -- and keeps its own clause.
    """
    spec = [c for c in conds
            if getattr(c, "kind", None) == "prescriber_specialty"
            and not c.negated and c.any_of]
    if len(spec) < 2:
        return conds
    titles: list[str] = []
    for c in spec:
        titles += [t for t in c.any_of if t not in titles]
    merged = spec[0].model_copy(update={"any_of": titles})
    _dropped("one_prescriber", len(spec) - 1)
    out, done = [], False
    for c in conds:
        if c in spec:
            if not done:
                out.append(merged)
                done = True
            continue
        out.append(c)
    return out


#: The order, once. `audit.stages` replays this same tuple, so the stages it
#: reports cannot drift from the stages that ran -- it used to apply `graded`
#: and `dedupe` the other way round and omit `one_prescriber` entirely, while
#: its docstring said the last entry was what the predictions file held.
CHAIN = (split_partners, negate, dedupe, graded, named_therapy, one_prescriber)


def chain(conds: list) -> list:
    """Every guard, in the one order they are correct in."""
    for fn in CHAIN:
        conds = fn(conds)
    return conds
