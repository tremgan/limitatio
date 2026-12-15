"""Build the drug half of the ATC vocabulary out of the snapshot.

No annotation and no judgement: every Spezialitaetenliste record carries an
atcCode, and its ingredients carry the substance names. A name maps to a set
rather than a single code, because a substance appears under a different branch
inside a combination product -- nivolumab is L01FF01 as Opdivo and L01FY02 as
Opdualag, and taking the last one seen loses the single-agent code.
"""

import argparse
import json
import pathlib

from limitatio_core.atc import fold
from limitatio_core.paths import data_dir

from . import pull


def _stem(w: str) -> str:
    """"Pembrolizumabum" -> "Pembrolizumab", "Fludarabini" -> "Fludarabin"."""
    low = w.lower()
    if low.endswith("um") and len(w) > 8:
        return w[:-2]
    # The genitive, which is what a salt form leaves behind: the SL lists
    # "Fludarabini phosphas", never "Fludarabin", so the bare INN a physician
    # writes was absent from the index for every substance dispensed as a salt.
    if low.endswith("i") and len(w) > 8:
        return w[:-1]
    return w


def delatinise(name: str) -> str:
    """"Pembrolizumabum" -> "Pembrolizumab".

    The Spezialitaetenliste lists substances in Latin and a clinical record
    writes the INN, so without this the index resolves the trademark and the
    Latin form but not the name a physician actually types. Per word, because
    "Insulinum glarginum" is two of them. Four characters minimum, which keeps
    the ending on short words like Natrium where stripping would be wrong.
    """
    return " ".join(_stem(w) for w in name.split())


def forms(name: str) -> set[str]:
    """Every spelling of a substance worth indexing.

    The head word alone as well as the whole phrase, because a salt or ester is
    two words in the SL and one word in a clinical record: "Irinotecani
    hydrochloridum trihydricum" is what the list says and "Irinotecan" is what
    the request says. Only when the head is long enough to be a substance name
    rather than "Acidum" or "Natrii".
    """
    name = name.strip()
    out = {name, delatinise(name)}
    head = name.split()
    if len(head) > 1:
        # Both spellings of the head. The stem rules fire on any long word
        # ending in "i" or "um", which is right for a genitive and wrong for a
        # trademark -- "Striverdi Respimat" indexed only "Striverd", so a
        # request naming the brand the way a physician writes it resolved to
        # nothing, and "Magnesium Diasporal" indexed "Magnesi".
        for form in (head[0], _stem(head[0])):
            if len(form) >= 7:
                out.add(form)
    return {o for o in out if o}


def build(items: list[dict]) -> dict[str, list[str]]:
    index: dict[str, set[str]] = {}
    for it in items:
        code = (it.get("atcCode") or "").strip().upper()
        if not code:
            continue
        names = [it.get("trademark") or ""]
        for mp in it.get("medicinalProducts") or []:
            for ing in mp.get("ingredients") or []:
                names.append(ing.get("substance") or "")
        for n in names:
            for variant in forms(n):
                if fold(variant):
                    index.setdefault(variant, set()).add(code)
    return {k: sorted(v) for k, v in sorted(index.items())}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--snapshot", type=pathlib.Path, default=None)
    ap.add_argument("--out", type=pathlib.Path, default=None)
    a = ap.parse_args()

    snap = a.snapshot or pull.latest(pull.data_dir())
    index = build(pull.load(snap))
    out = a.out or data_dir() / "atc-drugs.json"
    out.write_text(json.dumps(index, ensure_ascii=False, indent=0) + "\n")
    multi = sum(1 for v in index.values() if len(v) > 1)
    print(f"{snap.name} -> {out}  {len(index)} names, {multi} with more than one code")


if __name__ == "__main__":
    main()
