"""Rule-based compiler: the honest baseline the model has to beat.

It exists for two reasons. It is the number any LLM compiler must be reported
against, and it makes the pipeline work end to end today with no API key. The
LLM compiler slots in behind the same signature, `compile_block(block) ->
Limitatio`.

Precision over recall by design. Each rule emits the matched substring as its
span, so spans.verify passes by construction and spans.coverage measures what
the rules miss.
"""

import re

from limitatio_core.schema import (
    Age,
    AllOf,
    CombinationPartner,
    CrossReference,
    DoseCeiling,
    Limitatio,
    Obligation,
    PaymentMechanics,
    PrescriberSpecialty,
    PriorTherapy,
    RiskProfile,
)
from limitatio_core.vocab import specialty as canon_specialty

from .. import segment
from . import dedupe, graded, named_therapy, negate, one_prescriber, split_partners

NAME = "baseline"

PER = {
    "täglich": "day",
    "pro tag": "day",
    "wöchentlich": "week",
    "pro woche": "week",
    "monatlich": "month",
    "pro monat": "month",
    "pro verabreichung": "administration",
}

RE_DOSE = re.compile(
    r"maximale[rn]?\s+(?:Dosierung|Dosis)[^.]*?(\d+(?:[.,]\d+)?)\s*mg"
    r"(?:\s*(täglich|pro Tag|wöchentlich|pro Woche|monatlich|pro Monat|pro Verabreichung))?",
    re.IGNORECASE,
)
RE_CHILD_AGE = re.compile(r"Kindern?\s+ab\s+(\d+)\s+Jahren", re.IGNORECASE)
RE_ADULT = re.compile(r"\bErwachsenen\b", re.IGNORECASE)
RE_FIRST_LINE = re.compile(r"Erstlinien\w*", re.IGNORECASE)
RE_LATER_LINE = re.compile(r"ab\s+zweiter\s+Therapielinie|Zweitlinien\w*|\b2L\+?\b", re.IGNORECASE)
RE_PRIOR = re.compile(r"nach\s+vorangegangener\s+([^.;]{3,120})", re.IGNORECASE)
RE_COMBO = re.compile(r"[Ii]n\s+Kombination\s+mit\s+([A-ZÄÖÜ][\w-]{2,})")
RE_SPECIALTY = re.compile(r"Fach(?:ärzte|ärztinnen|arzt)\w*\s+(?:der|für)\s+([^.;,]{3,60})", re.IGNORECASE)
RE_RISK = re.compile(r"intermedi(?:ä|ae)r\w*\s*/\s*ung(?:ü|ue)nstig\w*\s+Risikoprofil", re.IGNORECASE)


def _conditions(seg: str) -> list:
    """High-precision rules over one routed 'condition' segment."""
    out = []

    if m := RE_DOSE.search(seg):
        per = PER.get((m.group(2) or "täglich").lower(), "day")
        out.append(DoseCeiling(span=m.group(0), mg=float(m.group(1).replace(",", ".")), per=per))

    # A paediatric floor beats the adult default: "Erwachsenen und Kindern ab 6
    # Jahren" means 6, not 18.
    if m := RE_CHILD_AGE.search(seg):
        out.append(Age(span=m.group(0), min_years=float(m.group(1))))
    elif m := RE_ADULT.search(seg):
        out.append(Age(span=m.group(0), min_years=18))

    # A line is a count of what came before: first line is nothing before it,
    # "ab zweiter Therapielinie" is at least one.
    if m := RE_FIRST_LINE.search(seg):
        out.append(PriorTherapy(span=m.group(0), min_count=0, max_count=0))
    elif m := RE_LATER_LINE.search(seg):
        out.append(PriorTherapy(span=m.group(0), min_count=1))

    if m := RE_PRIOR.search(seg):
        out.append(PriorTherapy(span=m.group(0), any_of=[m.group(1).strip()]))

    if m := RE_COMBO.search(seg):
        out.append(CombinationPartner(span=m.group(0), partner=m.group(1)))

    if m := RE_SPECIALTY.search(seg):
        # Through the vocabulary, which already returns every federal title a
        # phrase names. The raw capture runs to the next punctuation, so it
        # swallowed the conjunction and the verb -- "Endokrinologie oder",
        # "Neurologie erfolgen", "Pädiatrie beigezogen werden" -- and 179 of 344
        # values in the shipped artifact were exactly 60 characters, the cap.
        # Worse, the prose's disjunction came out as two ANDed conditions
        # against a case field that holds one string, so Evenity and Tymlos
        # required one prescriber to hold two federal titles at once. `any_of`
        # is already the disjunction; the titles belong in one condition.
        titles = canon_specialty(m.group(1))
        out.append(PrescriberSpecialty(span=m.group(0), any_of=titles or [m.group(1).strip()]))

    if m := RE_RISK.search(seg):
        out.append(RiskProfile(span=m.group(0), any_of=["intermediär", "ungünstig"]))

    return out


def compile_block(block: dict) -> Limitatio:
    html = block.get("description") or ""
    routed = segment.split_routed(html)
    conds = one_prescriber(named_therapy(graded(dedupe(negate(split_partners(
            [c for seg in routed.get("condition", []) for c in _conditions(seg)]))))))

    return Limitatio(
        trademark=block.get("trademark") or "",
        indication_code=block.get("indication_code"),
        valid_from=block.get("valid_from"),
        valid_to=block.get("valid_to"),
        text=segment.plain(html),
        entry=AllOf(of=conds) if conds else None,
        obligations=[Obligation(span=s, note="post-approval") for s in routed.get("obligation", [])],
        payment=[PaymentMechanics(span=s) for s in routed.get("payment", [])],
        cross_refs=[
            CrossReference(span=s, partner=(m.group(1) if (m := RE_COMBO.search(s)) else ""))
            for s in routed.get("cross_ref", [])
        ],
        requires_cost_approval=bool(routed.get("cost_approval")),
        transmit_code=segment.transmit_code(html),
        compiler=NAME,
    )
