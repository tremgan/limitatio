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

import json
import pathlib
import re


def fold(name: str) -> str:
    """Match on letters and digits only: "NT-pro BNP" and "NT-proBNP" are one
    thing, and the SL writes substances in Latin ("Pembrolizumabum")."""
    return re.sub(r"[^a-z0-9]", "", (name or "").lower())


def subsumes(prefix: str, code: str) -> bool:
    return bool(code) and code.upper().startswith(prefix.upper())


class Atc:
    """drug name -> codes, and class phrase -> code prefixes."""

    def __init__(self, drugs: dict[str, list[str]], classes: dict[str, list[str]]) -> None:
        self.drugs = {fold(k): set(v) for k, v in drugs.items()}
        self.classes = {fold(k): list(v) for k, v in classes.items()}

    @classmethod
    def load(cls, drugs: pathlib.Path, classes: pathlib.Path) -> "Atc":
        """The class file is a list of objects, not a mapping, so each entry can
        carry the note and the review flag a reader needs to check it."""
        rows = json.loads(classes.read_text())
        return cls(
            json.loads(drugs.read_text()),
            {r["phrase"]: r["prefixes"] for r in rows},
        )

    def codes(self, name: str) -> set[str]:
        """Every ATC code a name is listed under. A substance can have several:
        nivolumab is L01FF01 alone and L01FY02 inside Opdualag."""
        return self.drugs.get(fold(name), set())

    def prefixes(self, phrase: str) -> list[str]:
        return self.classes.get(fold(phrase), [])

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
