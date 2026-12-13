"""Deterministic segmentation and routing of a Limitatio description.

Measured over the 4,953 live limitation blocks (2026-12): 85% carry <br>, 48%
carry a bold run, and splitting on the markup yields segments averaging 168
characters with only 2 over 1,500. The markup does most of the parsing, so no
model is needed before this point.
"""

import html as _html
import re

SPLIT = re.compile(r"<br\s*/?>|</p>|</div>|</li>|</tr>", re.IGNORECASE)

# Only strip real tags. The source text carries raw unescaped "<" in clinical
# thresholds such as "<25 nmol/l", and a greedy r"<[^>]+>" eats everything up to
# the next genuine tag, silently deleting conditions. Found by spans.verify.
_TAGS = (
    "br|p|b|strong|em|i|u|a|span|div|ul|ol|li|table|thead|tbody|tr|td|th"
    "|html|head|body|title|meta|link|font|sub|sup|h[1-6]|hr|center|o:p"
)
TAG = re.compile(rf"</?(?:{_TAGS})\b[^>]*>", re.IGNORECASE)
DROP = re.compile(r"<(script|style)\b[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)
BOLD = re.compile(r"<(?:b|strong)>(.*?)</(?:b|strong)>", re.IGNORECASE | re.DOTALL)

PAYMENT = re.compile(
    r"Fabrikabgabepreis|erstattet dem Krankenversicherer|R(?:ü|ue)ckerstattung|Mehrwertsteuer",
    re.IGNORECASE,
)
COST_APPROVAL = re.compile(r"bedarf der Kostengutsprache|Kostengutsprache durch den", re.IGNORECASE)
TRANSMIT = re.compile(r"Code ist an den Krankenversicherer zu (?:ü|ue)bermitteln[:\s]*([\d.]+)", re.IGNORECASE)
CROSS_REF = re.compile(r"dessen Limitation|in dessen Limitierung|Kombinationspartner", re.IGNORECASE)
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
RESTRICTION = re.compile(
    r"\bdarf nur\b|\bd(?:ü|ue)rfen nur\b|\bkann nur\b|\bnur in\b|\bnur durch\b|"
    r"\bnur bei\b|\bnur f(?:ü|ue)r\b|Fach(?:arzt|(?:ä|ae)rzt)",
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


def plain(html: str) -> str:
    t = DROP.sub(" ", html or "")
    return re.sub(r"\s+", " ", _html.unescape(TAG.sub(" ", t))).strip()


def titles(html: str) -> list[str]:
    """Bolded runs, which in practice hold the indication heading."""
    return [plain(t) for t in BOLD.findall(html or "") if plain(t)]


def segments(html: str) -> list[str]:
    return [s for s in (plain(p) for p in SPLIT.split(html or "")) if s]


def route(seg: str) -> Route:
    """Cheap rules first. Only 'condition' segments need a model."""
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


def split_routed(html: str) -> dict[Route, list[str]]:
    out: dict[Route, list[str]] = {}
    sticky = False
    for s in segments(html):
        if SECTION_OBLIGATION.match(s):
            sticky = True
        r = route(s)
        if sticky and r == "condition" and not RESTRICTION.search(s):
            r = "obligation"
        out.setdefault(r, []).append(s)
    return out


def transmit_code(html: str) -> str | None:
    m = TRANSMIT.search(plain(html))
    return m.group(1) if m else None
