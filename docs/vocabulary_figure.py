"""Render one real Limitatio block with its conditions highlighted by kind.

Generated from eval/gold.json rather than drawn by hand, so the figure cannot
drift from the schema or invent prose the corpus does not contain. Monospace
text with a fixed advance width is what makes the highlight positions exact
without font metrics.

Highlights are translucent and drawn longest-first, so a span nested inside
another shows as a deeper tint rather than hiding it: "mindestens zwei
Therapien" is a line_of_therapy inside a longer prior_therapy, and both are
real readings of the same words.
"""
import json
import pathlib
import sys
from xml.sax.saxutils import escape

TRADEMARK = "Pomalidomid"
WRAP = 76
FS = 13.5           # font size
CW = FS * 0.6       # monospace advance, exact for the stack below
LH = 24             # line height
PAD = 28
W = 900

FONT = ("ui-monospace, SFMono-Regular, 'SF Mono', Menlo, Consolas, "
        "'DejaVu Sans Mono', monospace")
SANS = "ui-sans-serif, system-ui, -apple-system, 'Segoe UI', Helvetica, Arial, sans-serif"
GREY = "#9aa4af"    # the kinds this block does not use

# Ten kinds, ten colours chosen for separation on white rather than for taste.
COLOR = {
    "diagnosis": "#0072B2",
    "age": "#009E73",
    "severity": "#D55E00",
    "line_of_therapy": "#CC79A7",
    "prior_therapy": "#E69F00",
    "combination_partner": "#56B4E9",
    "prescriber_specialty": "#8C564B",
    "risk_profile": "#7F3FBF",
    "dose_ceiling": "#B22222",
    "lab_value": "#17807E",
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


def main() -> None:
    gold = json.loads(pathlib.Path("eval/gold.json").read_text())
    block = next(b for b in gold if b["trademark"].startswith(TRADEMARK))
    text, conds = block["text"], block["conditions"]

    # longest first, so a nested span lands on top of the one containing it
    spans = []
    for c in sorted(conds, key=lambda c: -len(c["span"])):
        at = text.find(c["span"])
        if at < 0:
            print(f"span not found verbatim, skipping: {c['span']!r}", file=sys.stderr)
            continue
        spans.append((at, at + len(c["span"]), c))

    out, y = [], PAD + 34

    for ls, ltext in wrap(text, WRAP):
        le = ls + len(ltext)
        for a, b, c in spans:
            if a >= le or b <= ls:
                continue
            x = PAD + (max(a, ls) - ls) * CW
            w = (min(b, le) - max(a, ls)) * CW
            out.append(f'<rect x="{x:.1f}" y="{y - FS + 2.5:.1f}" width="{w:.1f}" '
                       f'height="{FS + 5:.1f}" rx="3" fill="{COLOR[c["kind"]]}" '
                       f'fill-opacity="0.26"/>')
        # `textLength` pins the line to exactly len*CW regardless of which
        # monospace font the renderer picks. Without it the 0.6em advance is a
        # guess, it drifts a fraction per character, and by the end of a line
        # the highlight sits a whole character short of the word it marks.
        out.append(f'<text x="{PAD}" y="{y}" font-family="{FONT}" font-size="{FS}" '
                   f'textLength="{len(ltext) * CW:.1f}" lengthAdjust="spacing" '
                   f'fill="#1b1f24" xml:space="preserve">{escape(ltext)}</text>')
        y += LH

    # legend: the kinds this block carries, in the order they appear, then the
    # rest with an example from elsewhere in the corpus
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
        # a kind this block does not use is drawn entirely in grey: the colour
        # is the link to a highlight above it, so spending one on a kind that
        # highlights nothing here would send the reader hunting for it
        live = k in seen
        swatch = COLOR[k] if live else GREY
        out.append(f'<rect x="{PAD}" y="{y - 9.5}" width="11" height="11" rx="2.5" '
                   f'fill="{swatch}" fill-opacity="{0.26 if live else 0.5}" '
                   f'stroke="{swatch}" stroke-opacity="0.75"/>')
        out.append(f'<text x="{PAD + 20}" y="{y}" font-family="{FONT}" font-size="12" '
                   f'fill="{"#1b1f24" if live else GREY}">{escape(k)}</text>')
        out.append(f'<text x="{PAD + 192}" y="{y}" font-family="{SANS}" font-size="12" '
                   f'fill="{"#57606a" if live else GREY}">{escape(MEANS[k])}</text>')
        out.append(f'<text x="{PAD + 192}" y="{y + 14}" font-family="{FONT}" font-size="11.5" '
                   f'fill="{COLOR[k] if live else GREY}">{escape(VALUE[k](c))}</text>')
        y += 14
    y += PAD

    head = (f'<text x="{PAD}" y="{PAD + 4}" font-family="{SANS}" font-size="14.5" '
            f'font-weight="600" fill="#1b1f24">{escape(block["trademark"])} '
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
    print(f"{dst}  {len(svg)} bytes, {len(spans)} spans, "
          f"{len(present)} kinds in the block, {len(others)} shown from elsewhere")


main()
