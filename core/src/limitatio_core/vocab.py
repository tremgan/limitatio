"""Normalise the two closed-vocabulary fields.

Both exist for the same reason the ATC map does: a free-text field is where
"any", "two or more" and "Fachärzte" entered the data, because nothing in the
schema said otherwise. A closed vocabulary makes those unrepresentable, and a
canonical form lets a value written one way match the same value written
another, which is what "NYHA III und IV" against "NYHA III-IV" needs.

Severity is parsed rather than looked up. NYHA appears in eleven spellings in a
single publication, so a table of observed strings would miss the twelfth.
"""

import functools
import json
import os
import pathlib
import re

ROMAN = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5}


def _dir() -> pathlib.Path:
    return pathlib.Path(os.environ.get("LIMITATIO_VOCAB") or "vocab")


@functools.lru_cache(maxsize=1)
def specialties() -> dict[str, str]:
    """Every surface form to its federal title. Empty when the file is absent,
    so serving still works without the vocabulary shipped."""
    f = _dir() / "specialties.json"
    if not f.exists():
        return {}
    out = {}
    for row in json.loads(f.read_text()):
        for form in [row["canonical"], *row.get("variants", [])]:
            out[form.lower()] = row["canonical"]
    return out


def specialty(text: str) -> list[str]:
    """Every federal title named in the text.

    A list, not one value: the SL writes "Fachärzte der
    Rheumatologie/Dermatologie" and "Facharzt der Gynäkologie oder Onkologie",
    and returning the longest match alone silently drops the second specialty,
    which narrows the rule to something the text does not say.

    A title contained in another is dropped, since "Psychiatrie" inside
    "Kinder- und Jugendpsychiatrie und -psychotherapie" is the same mention.
    """
    low = (text or "").lower()
    # on word boundaries: "Neurologen" contains "urologen", and substring
    # matching turned every neurologist into a urologist as well
    hits = {
        c for form, c in specialties().items()
        if re.search(rf"\b{re.escape(form)}", low)
    }
    return sorted(h for h in hits if not any(h != o and h in o for o in hits))


@functools.lru_cache(maxsize=1)
def _scales() -> list[tuple[str, re.Pattern, set[str]]]:
    f = _dir() / "severity.json"
    if not f.exists():
        return []
    d = json.loads(f.read_text())
    return [(s["name"], re.compile(s["cue"], re.IGNORECASE), set(s["grades"])) for s in d["scales"]]


# Keyed by scale, so maxsize 1 evicted on every alternation and re-read the
# file: 4,000 alternating NYHA/SCHWERE lookups cost 0.072s and zero hits.
@functools.cache
def grades(scale: str) -> list[str]:
    """The scale's grades, low to high. The comparison needs an order and the
    file is the only place that knows it; `match.within` used to carry a
    hardcoded list that had no word grades in it at all, so "mittelschwer bis
    schwer" against a case recording "schwer" fell through to string equality
    and came back violated."""
    f = _dir() / "severity.json"
    if not f.exists():
        return []
    d = json.loads(f.read_text())
    if scale == "SCHWERE":
        return list(d.get("words_order") or [])
    for s in d["scales"]:
        if s["name"] == scale:
            return [g.upper() for g in s["grades"]]
    return []


@functools.lru_cache(maxsize=1)
def _words() -> dict[str, str]:
    f = _dir() / "severity.json"
    return json.loads(f.read_text())["words"] if f.exists() else {}


def severity(text: str) -> str | None:
    """"NYHA III und IV" and "NYHA-Klasse III-IV" both become "NYHA:III-IV".

    A range is kept as its endpoints rather than expanded, because the texts
    state bounds and an evaluator comparing bounds is what the Case needs.
    """
    if not text:
        return None
    for name, cue, scale_grades in _scales():
        if not cue.search(text):
            continue
        found = [g for g in re.findall(r"\b([IVX]+|[0-5]|[ABC])\b", text) if g.upper() in scale_grades]
        if found:
            lo, hi = found[0].upper(), found[-1].upper()
            return f"{name}:{lo}" if lo == hi else f"{name}:{lo}-{hi}"
        return name
    low = text.lower()
    # Every word the text uses, ranked by the scale, so "mittelschwerer bis
    # schwerer" keeps both ends instead of collapsing to the first one found --
    # the upper bound is half the claim.
    #
    # Matched at a word boundary with a German adjective ending, never as a bare
    # substring. "schwer" is a substring of "mittelschwer", so collecting
    # substrings turned "mittelschwer" into the range MITTEL-SCHWER and
    # "leichter bis mittelschwerer" into LEICHT-SCHWER, which spans the whole
    # scale and therefore cannot be violated by any patient: a block restricted
    # to mild-to-moderate accepted a severe one. The boundary also drops three
    # false positives the substring test had all along -- Schluckbeschwerden,
    # regelmässig and Leichtketten-Amyloidose each canonicalised to a grade.
    order = grades("SCHWERE")
    found = set()
    for word, canon in _words().items():
        if re.search(rf"\b{re.escape(word)}(?:e|es|er|en|em|ere[rnms]?)?\b", low):
            found.add(canon)
    if not found:
        return None
    unrankable = found - set(order)
    if unrankable:
        # A canon value the scale cannot rank has no position to compare, and
        # sorting it to the bottom would silently widen a range downwards.
        return None
    ranked = sorted(found, key=order.index)
    lo, hi = ranked[0], ranked[-1]
    return f"SCHWERE:{lo}" if lo == hi else f"SCHWERE:{lo}-{hi}"
