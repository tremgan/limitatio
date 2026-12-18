"""Everything read off a limitation block that is not a condition.

Which half a segment belongs to, by German cue, and the record built out of
those halves. Separated from `segment` because the two answer different
questions: decoding markup is the same job in German, French and Italian, while
deciding that "bedarf der Kostengutsprache" is a payment formality and "darf
nur" a restriction is a reading of one language, and `Accept-Language:
de|fr|it` each return equally authoritative text. A cue list is one language's,
and living here says so.

Separated from the compilers because routing is not compiling, and a compiler
fills `entry` and nothing else. The three buckets of prose this keeps --
payment formalities, post-approval duties, and references to another
preparation's limitation -- must be kept and must never reach an extractor,
which is a routing decision rather than a compiling one.

The model path does not route at all. It is handed the whole block, because the
cue list was deciding what the compiler could possibly find: a cue anywhere in
a <br>-delimited segment filed the whole segment, so an indication sitting
beside a stopping rule went to `obligation` and the model never saw it, in 426
of 1,600 texts.
"""

import re

from limitatio_core.schema import CrossReference, Limitatio, Obligation, PaymentMechanics

from .segment import MARKUP, Segmenter

PAYMENT = re.compile(
    r"Fabrikabgabepreis|erstattet dem Krankenversicherer|R(?:ü|ue)ckerstattung|Mehrwertsteuer",
    re.IGNORECASE,
)
COST_APPROVAL = re.compile(r"bedarf der Kostengutsprache|Kostengutsprache durch den", re.IGNORECASE)
CROSS_REF = re.compile(r"dessen Limitation|in dessen Limitierung|Kombinationspartner", re.IGNORECASE)
TRANSMIT = re.compile(r"Code ist an den Krankenversicherer zu (?:ü|ue)bermitteln[:\s]*([\d.]+)", re.IGNORECASE)
#: The partner named in a cross-reference. Capitalised because the preparation
#: is a trademark, and a lower-case word after "in Kombination mit" is prose.
RE_PARTNER = re.compile(r"[Ii]n\s+Kombination\s+mit\s+([A-ZÄÖÜ][\w-]{2,})")
# Duties attached to the request or to the registry, never criteria a patient
# meets. Two blocks of the annotated sample, Soliris and Vyndaqel, supplied 60
# of 99 excess conditions in the first Apertus run, almost all from prose like
# this reaching a model that then dutifully extracted it.
DUTY = re.compile(
    r"dokumentiert werden|zu dokumentieren|in einem Register|[-\w]*Register\b|"
    r"zu erfassen|erfasst werden|erfasst und berichtet|verschickt regelmässig|"
    r"Expertenbeirat|Referenzzentren|anonymisierte Patientendaten|"
    r"Kontaktadresse|ist verpflichtet|zu melden\b",
    re.IGNORECASE,
)

# A segment can carry a duty and a restriction at once: Soliris says the
# indication may be set "nur in Universitätszentren" in the same sentence that
# describes keeping the register. The restriction is the entry condition and
# wins, because losing it is a silent approval while keeping the duty with it
# only costs precision.
#: The opening of an indication. Same job as the restriction cues below and
#: the same justification: a segment carrying one of these states who the drug
#: is for, and an obligation cue elsewhere in it must not take the whole
#: segment away. Tagrisso 20518.02 puts "Zur Behandlung von erwachsenen
#: Patienten mit ... EGFR-T790M-Mutation" and "ist bei Auftreten einer
#: bestätigten Progression abzubrechen" in one <br>-delimited segment, and
#: `abzubrechen` sent both to `obligation`.
#:
#: Widening this rather than splitting the segment into sentences on purpose.
#: The markup is the author's own division and a sentence boundary is inference
#: on top of it, which German abbreviations make unreliable; and the rule this
#: module already states is that condition content wins, because losing it is a
#: silent approval while keeping a duty beside it only costs precision.
INDICATION_CUE = (
    r"\bZur (?:Behandlung|Therapie|Prophylaxe|Pr(?:ä|ae)vention)\b|"
    r"\bF(?:ü|ue)r die (?:Behandlung|Therapie)\b|"
    r"\bZur Zusatzbehandlung\b|\bals (?:adjuvante|neoadjuvante) Therapie\b"
)

RESTRICTION = re.compile(
    r"\bdarf nur\b|\bd(?:ü|ue)rfen nur\b|\bkann nur\b|\bnur in\b|\bnur durch\b|"
    r"\bnur bei\b|\bnur f(?:ü|ue)r\b|Fach(?:arzt|(?:ä|ae)rzt)|" + INDICATION_CUE,
    re.IGNORECASE,
)

# A heading that turns everything after it into post-approval prose. Routing is
# per segment and cannot see context, but these sections run to the end of the
# block in every text checked, so the route sticks. It is what separates
# Vyndaqel's "- NT-pro BNP >= 600pg/ml", an entry criterion, from its
# "- substanzieller klinischer Verschlechterung", a stopping rule, when the two
# are identical in form and differ only in what they sit under.
SECTION_OBLIGATION = re.compile(
    r"^\s*(Therapiefortsetzung|Therapiefortf(?:ü|ue)hrung|Therapieabbruch|"
    r"Abbruchkriterien|Verlaufskontrolle)\b",
    re.IGNORECASE,
)

OBLIGATION = re.compile(
    r"bis zur Progression|abzubrechen|ist die Behandlung|beschr(?:ä|ae)nkt|"
    r"Therapieabbruch|nicht l(?:ä|ae)nger als",
    re.IGNORECASE,
)

Route = str  # "payment" | "cost_approval" | "transmit" | "cross_ref" | "obligation" | "condition"


class Router:
    """One language's cue list over a `Segmenter`'s output."""

    def __init__(self, markup: Segmenter = MARKUP) -> None:
        self.markup = markup

    def route(self, seg: str) -> Route:
        """Cheap rules first. Only 'condition' segments carry a predicate."""
        if PAYMENT.search(seg):
            return "payment"
        if TRANSMIT.search(seg):
            return "transmit"
        if COST_APPROVAL.search(seg):
            return "cost_approval"
        if CROSS_REF.search(seg):
            return "cross_ref"
        if (OBLIGATION.search(seg) or DUTY.search(seg)) and not RESTRICTION.search(seg):
            return "obligation"
        return "condition"

    def tagged(self, html: str) -> list[tuple[str, Route]]:
        """The segments in the author's order, each with its route.

        The walk is here rather than in `split` because grouping by route
        discards the order, and the order is what a reader of the block sees:
        the annotated set stores these segments, and joining a grouped list
        back together yields the right characters in the wrong sequence.
        """
        out: list[tuple[str, Route]] = []
        sticky = False
        for s in self.markup.segments(html):
            if SECTION_OBLIGATION.match(s):
                sticky = True
            r = self.route(s)
            if sticky and r == "condition" and not RESTRICTION.search(s):
                r = "obligation"
            out.append((s, r))
        return out

    def split(self, html: str) -> dict[Route, list[str]]:
        out: dict[Route, list[str]] = {}
        for s, r in self.tagged(html):
            out.setdefault(r, []).append(s)
        return out

    def conditions(self, html: str) -> list[str]:
        return self.split(html).get("condition", [])

    def transmit_code(self, html: str) -> str | None:
        m = TRANSMIT.search(self.markup.plain(html))
        return m.group(1) if m else None

    def record(self, block: dict) -> Limitatio:
        """The whole record with `entry` left for a compiler to fill."""
        html = block.get("description") or ""
        routed = self.split(html)
        return Limitatio(
            trademark=block.get("trademark") or "",
            indication_code=block.get("indication_code"),
            valid_from=block.get("valid_from"),
            valid_to=block.get("valid_to"),
            text=self.markup.plain(html),
            entry=None,
            obligations=[Obligation(span=s, note="post-approval")
                         for s in routed.get("obligation", [])],
            payment=[PaymentMechanics(span=s) for s in routed.get("payment", [])],
            cross_refs=[
                CrossReference(span=s, partner=(m.group(1) if (m := RE_PARTNER.search(s)) else ""))
                for s in routed.get("cross_ref", [])
            ],
            requires_cost_approval=bool(routed.get("cost_approval")),
            transmit_code=self.transmit_code(html),
        )


#: ponytail: German only, because the corpus is. French and Italian are another
#: module of cues and a second instance, not a change to this class -- and the
#: honest first measurement is whether the rules compiler is worth having in
#: those languages at all.
DE = Router()
