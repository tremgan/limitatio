"""Recover the list structure a Limitatio block is written in.

Splitting on markup gives a flat bag of strings, and the logic of the text is
in its layout: a line ending in a colon introduces a list, an enumerator marks
its items, a line that is only "UND" is the operator between two groups, and
the introduction says whether the items are cumulative or alternatives.

Measured over one publication: 3,773 segments start with a bullet, 1,679 end
with a colon, 207 are nothing but a connective, and 204 say "einer oder
mehrere" outright. Flattening that discards the scope the disjunction lives in,
which is why asking a model to group four alternatives could never work: the
heading that makes them alternatives was not in its input.

This is deterministic, like the rest of segmentation. No model runs here.
"""

import re
from dataclasses import dataclass, field

# "I.", "II)", "1)", "2.", "a)", "-", "•": an item of the list above it
ENUM = re.compile(r"^\s*(?:[IVXivx]{1,4}[.)]|\d{1,2}[.)]|[a-z][.)]|[-–—•*])\s+")
# a line whose whole content is the operator between two groups
CONNECTIVE = re.compile(r"^\s*(und|oder|and|or)\s*[,.]?\s*$", re.IGNORECASE)
INTRO = re.compile(r":\s*$")

ANY = re.compile(
    r"eine[rs]?\s+oder\s+mehrere|einer?\s+der\s+folgenden|mindestens\s+ein(?:e|es|er)?\b"
    r"|eine[rs]?\s+(?:der\s+)?nachfolgenden",
    re.IGNORECASE,
)
ALL = re.compile(r"alle\s+(?:der\s+)?folgenden|kumulativ|s(?:ä|ae)mtliche|folgende\s+Kriterien", re.IGNORECASE)


@dataclass
class Clause:
    """A leaf: one thing to extract a condition from."""

    text: str


@dataclass
class Group:
    """A list and the connective that joins it.

    `intro` is kept because it carries the scope -- "Einer oder mehrere der
    folgenden Organschäden" is what makes its items alternatives, and a model
    asked about an item alone cannot see it.
    """

    connective: str  # "all" | "any"
    intro: str
    children: list = field(default_factory=list)


def connective_of(intro: str) -> str:
    """Cumulative unless the introduction says otherwise.

    `all` is the safe default: reading alternatives as cumulative
    over-constrains and refuses, reading cumulative as alternatives
    under-constrains and approves. The second is the dangerous direction.
    """
    if ANY.search(intro) and not ALL.search(intro):
        return "any"
    return "all"


def parse(segments: list[str]) -> list:
    """Flat segments to a one-level tree.

    One level, not arbitrary depth: plain text carries no indentation, so depth
    can only be guessed from enumerator style, and the texts checked never nest
    a list inside a list item. A deeper tree would be inference dressed as
    parsing.
    """
    out: list = []
    open_group: Group | None = None

    for seg in segments:
        s = seg.strip()
        if not s:
            continue

        if CONNECTIVE.match(s):
            # the operator between two groups: it joins them, and on its own it
            # states no condition, so it never becomes a clause
            if open_group and s.lower().startswith(("oder", "or")):
                open_group.connective = "any"
            continue

        if INTRO.search(s):
            open_group = Group(connective=connective_of(s), intro=s)
            out.append(open_group)
            continue

        if ENUM.match(s):
            item = Clause(ENUM.sub("", s).strip())
            if open_group is None:
                # a bare bullet with nothing introducing it: still a list, just
                # one whose heading was in the sentence before the <br>
                open_group = Group(connective="all", intro="")
                out.append(open_group)
            open_group.children.append(item)
            continue

        open_group = None
        out.append(Clause(s))

    return [n for n in out if not (isinstance(n, Group) and not n.children)]


def clauses(tree: list) -> list[str]:
    """Everything an extractor is asked about: the leaves and the introductions.

    An introduction is scope *and* a condition. "Zur Behandlung von
    postmenopausalen Frauen mit metastasiertem Brustkrebs:" names the disease
    the whole list is about, and dropping it as mere scaffolding lost six
    annotated conditions, four of them diagnoses. Same mistake as routing a
    duty away when the duty sentence also states a threshold: a structural rule
    that discards text containing conditions.
    """
    out = []
    for n in tree:
        if isinstance(n, Group):
            if n.intro:
                out.append(n.intro)
            out += [c.text for c in n.children]
        else:
            out.append(n.text)
    return out
