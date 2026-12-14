"""Render one real Limitatio block with its conditions highlighted by kind.

Generated from eval/gold.json rather than drawn by hand, so the figure cannot
drift from the schema or invent prose the corpus does not contain. Monospace
text with a fixed advance, pinned per line with `textLength`, is what makes the
highlight land on exactly the characters the span covers.

Spans overlap -- "mindestens zwei Therapien" is a line_of_therapy inside a
longer prior_therapy -- so the run under each character is painted as one band
per covering condition, stacked. Translucent tints were tried first and read as
a third colour rather than as two conditions.
"""
import json
import pathlib
import sys
from xml.sax.saxutils import escape

TRADEMARK = "Pomalidomid"
WRAP = 76
FS = 13.5           # font size
CW = FS * 0.6       # monospace advance, pinned by textLength below
LH = 28             # line height
HI = FS + 10        # highlight height
# Where the highlight starts, relative to the baseline, so the glyphs sit
# centred on it. With two bands the boundary then runs through the middle of
# the word rather than under it, which is the whole point: an overlapped span
# has to look like two conditions, not like one with a stripe beneath.
TOP = 0.35 * FS + HI / 2
PADX = 3.5          # breathing room at each end of a highlighted stretch
PAD = 28
W = 900

FONT = ("ui-monospace, SFMono-Regular, 'SF Mono', Menlo, Consolas, "
        "'DejaVu Sans Mono', monospace")
SANS = "ui-sans-serif, system-ui, -apple-system, 'Segoe UI', Helvetica, Arial, sans-serif"
INK = "#1b1f24"
GREY = "#9aa4af"    # the kinds this block does not use

# Ten kinds, ten hues: primaries and secondaries spread round the wheel rather
# than crowded into the dark end of it. The previous palette forced every colour
# dark enough to carry white text, which pushed yellow to olive and cyan to
# slate and left half of them looking alike. `_ink` picks black or white per
# colour instead, so a colour only has to be distinct, not dark.
#
# The kinds a block does not use render grey, so what matters most is that the
# ones appearing together stay apart, and that neighbours on the page are not
# neighbours on the wheel. Here that is blue, green, amber, magenta and purple:
# cyan went to risk_profile because it sat directly above diagnosis blue.
COLOR = {
    "diagnosis": "#2196F3",             # blue
    "age": "#4CAF50",                   # green
    "prior_therapy": "#FFC107",         # amber
    "line_of_therapy": "#EC407A",       # magenta
    "combination_partner": "#BA68C8",   # purple
    "severity": "#FF9800",              # orange
    "dose_ceiling": "#EF5350",          # red
    "risk_profile": "#26C6DA",          # cyan
    "lab_value": "#7986CB",             # indigo
    "prescriber_specialty": "#A1887F",  # brown
}
MEANS = {
    "diagnosis": "the disease the drug is reimbursed for",
    "age": "an age bound, decoded to years",
    "severity": "a stated stage or grade, from a closed vocabulary",
    "line_of_therapy": "which line of treatment this is",
    "prior_therapy": "a treatment required before this one, and its outcome",
    "combination_partner": "a drug this one must be given with",
    "prescriber_specialty": "who is allowed to prescribe it",
    "risk_profile": "a named risk stratum",
    "dose_ceiling": "a maximum dose, with its period",
    "lab_value": "a measured threshold: analyte, operator, value, unit",
}
VALUE = {
    "diagnosis": lambda c: " / ".join(c.get("any_of") or []),
    "age": lambda c: f"min_years {c.get('min_years')}"
                     + (f", max_years {c['max_years']}" if c.get("max_years") else ""),
    "severity": lambda c: str(c.get("level")),
    "line_of_therapy": lambda c: f"min_line {c.get('min_line')}"
                                 + (f", max_line {c['max_line']}" if c.get("max_line") else ", no max"),
    "prior_therapy": lambda c: " / ".join(c.get("any_of") or []) + f", outcome {c.get('outcome')}",
    "combination_partner": lambda c: str(c.get("partner")),
    "prescriber_specialty": lambda c: " / ".join(c.get("any_of") or []),
    "risk_profile": lambda c: " / ".join(c.get("any_of") or []),
    "dose_ceiling": lambda c: (f"{c.get('mg'):g} mg every {c['per_n']} {c.get('per')}s"
                               if (c.get("per_n") or 1) > 1
                               else f"{c.get('mg'):g} mg per {c.get('per')}"),
    "lab_value": lambda c: f"{c.get('analyte')} {c.get('op')} {c.get('value'):g} {c.get('unit') or ''}".strip(),
}


def _contrast(hex_colour: str) -> float:
    """WCAG contrast of the dark ink on this colour."""
    def chan(v):
        v /= 255
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (int(hex_colour[i : i + 2], 16) for i in (1, 3, 5))
    lum = 0.2126 * chan(r) + 0.7152 * chan(g) + 0.0722 * chan(b)
    return (lum + 0.05) / 0.05


def _check() -> None:
    """A highlight no one can read the text off is not a highlight.

    Every colour carries the same dark ink, which is not only simpler than
    choosing per colour: a run where two spans overlap is painted in two
    colours under one line of text, so a per-colour ink would have to be
    legible on both at once. One ink for all of them makes that impossible to
    get wrong, and it is what keeps the palette bright rather than forcing
    every hue dark enough for white text.
    """
    bad = {k: round(_contrast(c), 2) for k, c in COLOR.items() if _contrast(c) < 4.5}
    if bad:
        print(f"{INK} text fails AA on: {bad}", file=sys.stderr)
        raise SystemExit(1)


def wrap(text: str, width: int):
    """Lines as (start_offset, text), breaking on spaces, offsets into `text`."""
    lines, i = [], 0
    while i < len(text):
        if len(text) - i <= width:
            lines.append((i, text[i:]))
            break
        cut = text.rfind(" ", i, i + width + 1)
        cut = cut if cut > i else i + width
        lines.append((i, text[i:cut]))
        i = cut + 1 if text[cut : cut + 1] == " " else cut
    return lines


def runs(ls: int, ltext: str, spans):
    """The line split where its set of covering conditions changes.

    Yields (start_col, end_col, kinds, pad_left, pad_right). A run covered by
    two conditions is what an overlap looks like, and it gets one band per kind
    rather than a blend.

    The padding flags are only true at the outer edges of a highlighted stretch.
    Padding every run would widen the internal boundary where an overlap starts
    too, and the two runs would then overlap and paint one colour over the
    other -- exactly the seam the padding is supposed to avoid.
    """
    le = ls + len(ltext)
    cover = [tuple(c["kind"] for a, b, c in spans if a <= i < b) for i in range(ls, le)]
    start = 0
    for i in range(1, len(cover) + 1):
        if i == len(cover) or cover[i] != cover[start]:
            yield (start, i, cover[start],
                   start == 0 or not cover[start - 1],
                   i == len(cover) or not cover[i])
            start = i


def main() -> None:
    _check()
    gold = json.loads(pathlib.Path("eval/gold.json").read_text())
    block = next(b for b in gold if b["trademark"].startswith(TRADEMARK))
    text, conds = block["text"], block["conditions"]

    spans = []
    for c in sorted(conds, key=lambda c: -len(c["span"])):
        at = text.find(c["span"])
        if at < 0:
            print(f"span not found verbatim, skipping: {c['span']!r}", file=sys.stderr)
            continue
        spans.append((at, at + len(c["span"]), c))

    out, y = [], PAD + 36

    for ls, ltext in wrap(text, WRAP):
        for a, b, kinds, lpad, rpad in runs(ls, ltext, spans):
            x, w = PAD + a * CW, (b - a) * CW
            rx, rw = x - PADX * lpad, w + PADX * (lpad + rpad)
            for j, k in enumerate(kinds):          # one band per covering kind
                h = HI / len(kinds)
                out.append(f'<rect x="{rx:.1f}" y="{y - TOP + j * h:.1f}" width="{rw:.1f}" '
                           f'height="{h:.1f}" fill="{COLOR[k]}"/>')
            out.append(f'<text x="{x:.1f}" y="{y}" font-family="{FONT}" font-size="{FS}" '
                       f'textLength="{w:.1f}" lengthAdjust="spacing" '
                       f'fill="{INK}" '
                       f'xml:space="preserve">{escape(ltext[a:b])}</text>')
        y += LH

    present, seen = [], set()
    for _, _, c in sorted(spans, key=lambda s: s[0]):
        if c["kind"] not in seen:
            seen.add(c["kind"])
            present.append(c)
    others = []
    for k in COLOR:
        if k in seen:
            continue
        ex = next((c for b in gold for c in b["conditions"] if c["kind"] == k), None)
        if ex:
            others.append(ex)

    y += 16
    for c in present + others:
        y += 21
        k = c["kind"]
        live = k in seen
        out.append(f'<rect x="{PAD}" y="{y - 10}" width="12" height="12" '
                   f'fill="{COLOR[k] if live else "#ffffff"}" '
                   f'stroke="{GREY}" stroke-width="{0 if live else 1}"/>')
        out.append(f'<text x="{PAD + 22}" y="{y}" font-family="{FONT}" font-size="12" '
                   f'fill="{INK if live else GREY}">{escape(k)}</text>')
        out.append(f'<text x="{PAD + 194}" y="{y}" font-family="{SANS}" font-size="12" '
                   f'fill="{"#57606a" if live else GREY}">{escape(MEANS[k])}</text>')
        out.append(f'<text x="{PAD + 194}" y="{y + 14}" font-family="{FONT}" font-size="11.5" '
                   f'fill="{"#57606a" if live else GREY}">{escape(VALUE[k](c))}</text>')
        y += 14
    y += PAD

    head = (f'<text x="{PAD}" y="{PAD + 4}" font-family="{SANS}" font-size="14.5" '
            f'font-weight="600" fill="{INK}">{escape(block["trademark"])} '
            f'{escape(block["indication_code"])}</text>')

    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{y:.0f}" '
           f'viewBox="0 0 {W} {y:.0f}" role="img" '
           f'aria-label="A Spezialitaetenliste limitation block with each compiled condition '
           f'highlighted in the colour of its kind">'
           f'<rect width="{W}" height="{y:.0f}" rx="8" fill="#ffffff" stroke="#d8dee4"/>'
           + head + "".join(out) + "</svg>\n")

    dst = pathlib.Path("docs/condition-vocabulary.svg")
    dst.parent.mkdir(exist_ok=True)
    dst.write_text(svg)
    worst = min(COLOR, key=lambda k: _contrast(COLOR[k]))
    print(f"{dst}  {len(svg)} bytes, {len(spans)} spans, "
          f"{len(present)} kinds in the block, {len(others)} greyed; "
          f"lowest ink contrast {worst} {_contrast(COLOR[worst]):.2f}:1")


main()
