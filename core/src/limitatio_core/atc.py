"""ATC lookup and subsumption.

The hierarchy is inside the code, which is the whole reason this is cheap:
L01FF02 is L -> antineoplastic, L01 -> cytostatic, L01F -> monoclonal
antibody, L01FF -> PD-1/PD-L1 inhibitor. So "is this drug a checkpoint
inhibitor" is a prefix test, with no reasoner, no licence and no server.

Two halves, with very different trust. `drugs` is mechanical: it falls out of
the Spezialitaetenliste itself, every record carrying an atcCode. `classes` is
curated, because a German class phrase does not correspond to one branch --
"Checkpoint-Inhibitoren" is L01FF plus part of L01FY plus the CTLA-4 agents --
and a wrong entry produces a confidently wrong verdict with a perfectly valid
span attached. Unreviewed entries resolve to nothing rather than to a guess.
"""

import functools
import json
import os
import pathlib
import re


def fold(name: str) -> str:
    """Match on letters and digits only: "NT-pro BNP" and "NT-proBNP" are one
    thing, and the SL writes substances in Latin ("Pembrolizumabum")."""
    return re.sub(r"[^a-z0-9]", "", (name or "").lower())


def subsumes(prefix: str, code: str) -> bool:
    return bool(code) and code.upper().startswith(prefix.upper())


# What a Limitatio writes around a drug name and a case does not. Measured over
# the therapy concepts three runs produced: of 89 that resolved to nothing, 30
# were real drugs wearing one of these -- a parenthetical gloss
# ("Atezolizumab (TECENTRIQ)"), a route ("intravenösem Nivolumab"), or a slash
# pair ("Methotrexat/Adalimumab"). None of them needed a terminology; they
# needed the name to be found.
_PAREN = re.compile(r"\s*\([^)]*\)")
_ROUTE = re.compile(
    r"^(?:intraven(?:ö|oe)s|oral|per\s?os|subkutan|s\.c\.|i\.v\.|inhalativ|topisch|"
    r"systemisch|niedrigdosiert|normaldosiert|hochdosiert)\w*\s+",
    re.IGNORECASE,
)


def variants(name: str) -> list[str]:
    """The forms of a name worth looking up, longest first."""
    s = _PAREN.sub("", name or "").strip()
    s = _ROUTE.sub("", s).strip(" .,;")
    # The raw name first, because stripping can destroy a curated entry: the
    # route regex turned "systemische Behandlung" into "Behandlung", so the
    # modality of that exact name could never be hit, and "orale Antidiabetika"
    # resolved through the bare "Antidiabetika" entry instead of its own --
    # harmless only while the two carry the same prefixes.
    out = [(name or "").strip(), s]
    # "Methotrexat/Adalimumab" and "Prednison bzw. Prednisolon" are two names in
    # one field. Either resolving is enough to call the concept a drug.
    out += [p.strip() for p in re.split(r"\s*(?:/|\+|\bbzw\.?\b)\s*", s) if p.strip()]
    return [v for v in dict.fromkeys(out) if v]


class Atc:
    """drug name -> codes, and class phrase -> code prefixes."""

    def __init__(self, drugs: dict[str, list[str]], classes: dict[str, list[str]],
                 modalities: list[str] | None = None) -> None:
        self.drugs = {fold(k): set(v) for k, v in drugs.items()}
        self.classes = {fold(k): list(v) for k, v in classes.items()}
        self.modalities = {fold(m) for m in (modalities or [])}

    @classmethod
    def load(cls, drugs: pathlib.Path, classes: pathlib.Path,
             modalities: pathlib.Path | None = None) -> "Atc":
        """The class file is a list of objects, not a mapping, so each entry can
        carry the note and the review flag a reader needs to check it."""
        rows = json.loads(classes.read_text())
        mods = []
        if modalities is not None and modalities.exists():
            mods = [r["phrase"] for r in json.loads(modalities.read_text())["phrases"]]
        return cls(
            json.loads(drugs.read_text()),
            {r["phrase"]: r["prefixes"] for r in rows},
            mods,
        )

    def codes(self, name: str) -> set[str]:
        """Every ATC code a name is listed under. A substance can have several:
        nivolumab is L01FF01 alone and L01FY02 inside Opdualag."""
        out: set[str] = set()
        for v in variants(name):
            out |= self.drugs.get(fold(v), set())
        return out

    def prefixes(self, phrase: str) -> list[str]:
        """Every branch the phrase names, not the first one found.

        `codes` unions across the split variants and this short-circuited, so
        "Steroiden/Immunsuppressiva" resolved to H02AB alone and silently
        dropped L04A, which makes `covers` answer False where it should answer
        True. The refusing direction, but still wrong.
        """
        out: list[str] = []
        for v in variants(phrase):
            for pre in self.classes.get(fold(v), []):
                if pre not in out:
                    out.append(pre)
        return out

    def known(self, concept: str) -> bool:
        """Is this a therapy at all -- a drug, a class, or a named modality?

        What `compiler.named_therapy` asks. Wider than `codes` or `prefixes`,
        because radiotherapy and stem-cell transplantation are real prior
        treatments with no ATC code at all: `therapy-modalities.json` carries
        those, which makes them nameable here while `covers` still answers None,
        since they subsume nothing.
        """
        if self.codes(concept):
            return True
        if any(fold(v) in self.classes or fold(v) in self.modalities
               for v in variants(concept)):
            return True
        # Per word, because the therapy is often named inside a longer phrase:
        # "Nichtansprechen auf Chemotherapie", "Rituximab-enthaltende Therapie",
        # "Fluoropyrimidin-basierter Therapie in Kombination mit Irinotecan".
        # Deliberately not in `codes`: this is only ever asked "is this a
        # therapy", and letting it widen `covers` would place a drug inside a
        # class because the two phrases share a word, which is a wrong verdict
        # with a valid span attached.
        for w in re.split(r"[\s/,;()+-]+", concept or ""):
            f = fold(w)
            if len(f) >= 6 and (f in self.drugs or f in self.classes or f in self.modalities):
                return True
        return False

    def covers(self, phrase: str, name: str) -> bool | None:
        """Is `name` a member of the class `phrase`?

        None when either side is unknown, which is the answer that matters: an
        unresolved concept has to stay unknown rather than resolve to False,
        because under negation False reads as "satisfied".
        """
        pre, got = self.prefixes(phrase), self.codes(name)
        if not pre or not got:
            return None
        return any(subsumes(p, c) for p in pre for c in got)


@functools.lru_cache(maxsize=1)
def default() -> "Atc | None":
    """The vocabulary, if it was shipped. None when it was not.

    Serving must work without it: an evaluator that refuses to answer because a
    data file is absent is worse than one that falls back to lexical matching.
    """
    drugs = pathlib.Path(os.environ.get("LIMITATIO_DATA") or "data") / "atc-drugs.json"
    vocab = pathlib.Path(os.environ.get("LIMITATIO_VOCAB") or "vocab")
    classes = vocab / "atc-classes.json"
    if not (drugs.exists() and classes.exists()):
        return None
    return Atc.load(drugs, classes, vocab / "therapy-modalities.json")
