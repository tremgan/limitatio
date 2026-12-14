"""Render one real Limitatio block with its conditions underlined by kind.

Generated from eval/gold.json rather than drawn by hand, so the figure cannot
drift from the schema or invent prose the corpus does not contain. Monospace
text with a fixed advance width is what makes the underline positions exact
without font metrics.
"""
import json
import pathlib
import sys
from xml.sax.saxutils import escape

TRADEMARK = "Pomalidomid"
WRAP = 76
FS = 13.5           # font size
CW = FS * 0.6       # monospace advance, exact for the stack below
LH = 21             # line height
LANE = 5            # underline bar height + gap
PAD = 28
W = 940

FONT = ("ui-monospace, SFMono-Regular, 'SF Mono', Menlo, Consolas, "
        "'DejaVu Sans Mono', monospace")
SANS = "ui-sans-serif, system-ui, -apple-system, 'Segoe UI', Helvetica, Arial, sans-serif"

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

    # every condition's character range, longest first so a nested span gets a
    # lane of its own rather than hiding under its container
    spans = []
    for c in sorted(conds, key=lambda c: -len(c["span"])):
        at = text.find(c["span"])
        if at < 0:
            print(f"span not found verbatim, skipping: {c['span']!r}", file=sys.stderr)
            continue
        spans.append((at, at + len(c["span"]), c))

    lines = wrap(text, WRAP)
    out, y = [], PAD + 46

    # the block, line by line, with a lane of coloured bars under each
    rows = []
    for ls, ltext in lines:
        le = ls + len(ltext)
        here = [(max(a, ls), min(b, le), c) for a, b, c in spans if a < le and b > ls]
        lanes: list[list] = []
        for a, b, c in here:
            for lane in lanes:
                if all(b <= x or a >= y_ for x, y_, _ in lane):
                    lane.append((a, b, c))
                    break
            else:
                lanes.append([(a, b, c)])
        rows.append((ls, ltext, lanes))

    for ls, ltext, lanes in rows:
        out.append(f'<text x="{PAD}" y="{y}" font-family="{FONT}" font-size="{FS}" '
                   f'fill="#1b1f24" xml:space="preserve">{escape(ltext)}</text>')
        for li, lane in enumerate(lanes):
            by = y + 5 + li * LANE
            for a, b, c in lane:
                x = PAD + (a - ls) * CW
                out.append(f'<rect x="{x:.1f}" y="{by}" width="{(b - a) * CW:.1f}" height="3" '
                           f'rx="1.5" fill="{COLOR[c["kind"]]}"/>')
        y += LH + max(0, len(lanes) - 1) * LANE + (6 if lanes else 0)

    # legend: the kinds this block carries, then the rest with corpus examples
    present = []
    seen = set()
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

    y += 20
    out.append(f'<text x="{PAD}" y="{y}" font-family="{SANS}" font-size="12.5" font-weight="600" '
               f'fill="#1b1f24">What the compiler read out of it</text>')
    y += 10
    for c in present + others:
        y += 21
        k = c["kind"]
        out.append(f'<rect x="{PAD}" y="{y - 9}" width="11" height="11" rx="2.5" fill="{COLOR[k]}"/>')
        out.append(f'<text x="{PAD + 20}" y="{y}" font-family="{FONT}" font-size="12" '
                   f'fill="#1b1f24" font-weight="600">{escape(k)}</text>')
        out.append(f'<text x="{PAD + 200}" y="{y}" font-family="{SANS}" font-size="12" '
                   f'fill="#57606a">{escape(MEANS[k])}</text>')
        out.append(f'<text x="{PAD + 200}" y="{y + 14}" font-family="{FONT}" font-size="11.5" '
                   f'fill="{COLOR[k]}">{escape(VALUE[k](c))}</text>')
        if k not in seen:
            out.append(f'<text x="{PAD + 640}" y="{y + 14}" font-family="{SANS}" font-size="10.5" '
                       f'fill="#8c959f">not in this block</text>')
        y += 14

    y += 24
    foot = ("Ten kinds in the schema; this block carries five. An underline sits under the exact "
            "characters the condition was read from, and that span is stored with it: it is at once "
            "the hallucination guard, the recall measure and the citation a physician can check. "
            "Two lanes under one phrase mean two conditions read the same words differently.")
    words, line, flow = foot.split(), "", []
    for w in words:
        if len(line) + len(w) + 1 > 112:
            flow.append(line)
            line = w
        else:
            line = f"{line} {w}".strip()
    flow.append(line)
    for i, part in enumerate(flow):
        out.append(f'<text x="{PAD}" y="{y + i * 15}" font-family="{SANS}" font-size="11" '
                   f'fill="#57606a">{escape(part)}</text>')
    y += 15 * len(flow) + 16

    head = (f'<text x="{PAD}" y="{PAD + 6}" font-family="{SANS}" font-size="15" font-weight="600" '
            f'fill="#1b1f24">{escape(block["trademark"])} {escape(block["indication_code"])}'
            f' &#8212; one limitation block</text>'
            f'<text x="{PAD}" y="{PAD + 25}" font-family="{SANS}" font-size="11.5" fill="#57606a">'
            f'Spezialitätenliste prose, and the conditions compiled out of it</text>')

    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{y}" '
           f'viewBox="0 0 {W} {y}" role="img" '
           f'aria-label="A Spezialitaetenliste limitation block with each compiled condition '
           f'underlined in the colour of its kind">'
           f'<rect width="{W}" height="{y}" rx="8" fill="#ffffff" stroke="#d8dee4"/>'
           + head + "".join(out) + "</svg>\n")

    dst = pathlib.Path("docs/condition-vocabulary.svg")
    dst.parent.mkdir(exist_ok=True)
    dst.write_text(svg)
    print(f"{dst}  {len(svg)} bytes, {len(spans)} spans, "
          f"{len(present)} kinds in the block, {len(others)} shown from elsewhere")


main()
