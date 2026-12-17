"""Render one real Limitatio block with its conditions marked up by kind.

Generated from eval/gold.json rather than drawn by hand, so the figure cannot
drift from the schema or invent prose the corpus does not contain.

Two things are worth knowing before changing the layout.

The body is set in a proportional sans, which has no fixed advance to count in.
Each run is therefore emitted with `textLength`, which pins it to the width this
script measured, whatever font the viewer actually resolves. Line breaking uses
measured widths too, but only to decide where to break: if the metrics are off,
or missing entirely on a machine with no system sans, the breaks move and the
marks still land on exactly the right characters.

Spans overlap -- "mindestens zwei Therapien" is a prior_therapy count inside a
longer prior_therapy -- and the overlap takes a neutral tint with one 2px rule
per condition stacked beneath it. Splitting the tint in two horizontally was
tried first and cut through the middle of the letters.
"""
import json
import pathlib
import re
import sys
from xml.sax.saxutils import escape

TRADEMARK = "Pomalidomid"
W = 900
PAD = 32
BODY = 15.5                 # clinical prose
LH = round(BODY * 1.65)     # generous, because the German is dense
MONO = 11.5                 # codes, schema keys, parsed values
PADX = 4                    # breathing room at each end of a marked stretch
RULE = 2                    # the coloured bottom border

SANS = ("Inter, 'IBM Plex Sans', 'Source Sans 3', system-ui, -apple-system, "
        "'Segoe UI', Roboto, Helvetica, Arial, sans-serif")
FONT = ("'IBM Plex Mono', ui-monospace, SFMono-Regular, Menlo, Consolas, "
        "'DejaVu Sans Mono', monospace")

COLOR: dict[str, str] = {}

INK = "#111827"       # the body, and text on a tint
HEAD = "#0F172A"
MUTED = "#64748B"
FAINT = "#94A3B8"
HAIR = "#E2E8F0"      # dividers and inactive dots
PILL_BG = "#F1F5F9"
PILL_INK = "#334155"
NEUTRAL = "#94A3B8"   # the tint an overlap takes instead of a split

# Ten kinds, ten hues, no amber. The five a block does not use render grey, so
# what matters is that the ones appearing together stay apart -- and that
# neighbours on the page are not neighbours on the wheel. Here combination
# partner sits directly above diagnosis, age beside line of therapy, and line
# of therapy overlaps prior therapy, so those three pairs are placed furthest
# apart.
def _kind_colours() -> dict[str, str]:
    """The nine kind colours, read from the page's own vocabulary.

    The figure is the README's argument that a colour means a kind, so its
    tints have to be the ones the running page uses. `frontend/src/vocab.js`
    is the source, and a second copy here would be free to drift from it. It
    was `static/style.css` until the page moved to a built bundle, where the
    hues survive only as `color-mix` arguments inside a hashed file.
    """
    js = (pathlib.Path(__file__).resolve().parents[1]
          / "frontend/src/vocab.js").read_text(encoding="utf-8")
    found = dict(re.findall(r"^\s*(\w+):\s*\"(#[0-9A-Fa-f]{6})\"", js, re.MULTILINE))
    missing = set(LABEL) - set(found)
    if missing:
        raise SystemExit(f"vocab.js has no colour for: {sorted(missing)}")
    return found


LABEL = {
    "diagnosis": "Diagnosis",
    "age": "Age",
    "severity": "Severity",
    "prior_therapy": "Prior Therapy",
    "combination_partner": "Combination Partner",
    "prescriber_specialty": "Prescriber Specialty",
    "risk_profile": "Risk Profile",
    "dose_ceiling": "Dose Ceiling",
    "lab_value": "Lab Value",
}
MEANS = {
    "diagnosis": "the disease the drug is reimbursed for",
    "age": "an age bound, decoded to years",
    "severity": "a stated stage or grade, from a closed vocabulary",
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
                     + (f"   max_years {c['max_years']}" if c.get("max_years") else ""),
    "severity": lambda c: str(c.get("level")),
    "prior_therapy": lambda c: (" / ".join(c.get("any_of") or []) or "by count")
                               + (f"   min_count {c['min_count']}" if c.get("min_count") is not None
                                  else "")
                               + (f"   max_count {c['max_count']}" if c.get("max_count") is not None
                                  else "")
                               + f"   outcome {c.get('outcome')}",
    "combination_partner": lambda c: str(c.get("partner")),
    "prescriber_specialty": lambda c: " / ".join(c.get("any_of") or []),
    "risk_profile": lambda c: " / ".join(c.get("any_of") or []),
    "dose_ceiling": lambda c: (f"{c.get('mg'):g} mg every {c['per_n']} {c.get('per')}s"
                               if (c.get("per_n") or 1) > 1
                               else f"{c.get('mg'):g} mg per {c.get('per')}"),
    "lab_value": lambda c: f"{c.get('analyte')} {c.get('op')} {c.get('value'):g} "
                           f"{c.get('unit') or ''}".strip(),
}

_SANS_FILES = [
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
]
_MONO_FILES = [
    "/System/Library/Fonts/Menlo.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
]
#: Sampling factor. PIL takes an integer pixel size, and 15.5px rounded to 16
#: is a 3 per cent error on every width; measuring at 4x and dividing is not.
_OVER = 4


def _measurer(size: float, mono: bool = False):
    """Advance width of a string at `size`, from a system font if there is one.

    A monospace string has to be measured with a monospace font. Measuring the
    pills with the sans produced widths half the truth, and `textLength` then
    stretched the glyphs across the gap -- the parsed values came out spelled
    with spaces between the letters.
    """
    for path in _MONO_FILES if mono else _SANS_FILES:
        if pathlib.Path(path).exists():
            try:
                from PIL import ImageFont

                font = ImageFont.truetype(path, round(size * _OVER))
                return lambda s: font.getlength(s) / _OVER
            except Exception:  # noqa: BLE001 -- any failure falls back to the estimate
                break
    print(f"no system {'mono' if mono else 'sans'} found, estimating", file=sys.stderr)
    return lambda s: len(s) * size * (0.6 if mono else 0.52)


def wrap(text: str, width: float, measure):
    """Lines as (start_offset, line), broken on spaces, offsets into `text`."""
    lines, start, cur = [], 0, ""
    for word in text.split(" "):
        trial = f"{cur} {word}".strip()
        if cur and measure(trial) > width:
            lines.append((start, cur))
            start += len(cur) + 1
            cur = word
        else:
            cur = trial
    if cur:
        lines.append((start, cur))
    return lines


def runs(ls: int, ltext: str, spans):
    """The line split where its set of covering conditions changes.

    Yields (start, end, kinds, pad_left, pad_right), offsets into `ltext`. The
    padding flags are true only at the outer edges of a marked stretch: padding
    an internal boundary would push the two sides of an overlap into each other.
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


def pill(x, y, text, measure):
    """A neutral chip carrying a parsed value. Returns its svg and its width."""
    inner = measure(text)
    w, h = inner + 18, MONO + 9
    rect = (f'<rect x="{x:.1f}" y="{y - MONO + 1:.1f}" width="{w:.1f}" height="{h:.1f}" '
            f'rx="4" fill="{PILL_BG}"/>')
    label = (f'<text x="{x + 9:.1f}" y="{y + 1.5:.1f}" font-family="{FONT}" '
             f'font-size="{MONO}" textLength="{inner:.1f}" '
             f'lengthAdjust="spacingAndGlyphs" fill="{PILL_INK}">{escape(text)}</text>')
    return [rect, label], w


def main() -> None:
    COLOR.update(_kind_colours())
    gold = json.loads(pathlib.Path("eval/gold.json").read_text())
    block = next(b for b in gold if b["trademark"].startswith(TRADEMARK))
    text, conds = block["text"], block["conditions"]

    body, title = _measurer(BODY), _measurer(17)
    mono = _measurer(MONO, mono=True)

    spans = []
    for c in sorted(conds, key=lambda c: -len(c["span"])):
        at = text.find(c["span"])
        if at < 0:
            print(f"span not found verbatim, skipping: {c['span']!r}", file=sys.stderr)
            continue
        spans.append((at, at + len(c["span"]), c))

    out = []

    # header: the preparation, its SL code as a chip, then a rule
    y = PAD + 14
    out.append(f'<text x="{PAD}" y="{y}" font-family="{SANS}" font-size="17" '
               f'font-weight="600" fill="{HEAD}">{escape(block["trademark"])}</text>')
    chip, _ = pill(PAD + title(block["trademark"]) + 14, y - 2,
                   f'SL-Code {block["indication_code"]}', mono)
    out += chip
    y += 20
    out.append(f'<line x1="{PAD}" y1="{y}" x2="{W - PAD}" y2="{y}" stroke="{HAIR}"/>')

    # the block itself
    y += 36
    top, bot = 0.80 * BODY, 0.26 * BODY
    for ls, ltext in wrap(text, W - 2 * PAD, body):
        for a, b, kinds, lpad, rpad in runs(ls, ltext, spans):
            x, w = PAD + body(ltext[:a]), body(ltext[a:b])
            rx, rw = x - PADX * lpad, w + PADX * (lpad + rpad)
            if kinds:
                tint = NEUTRAL if len(kinds) > 1 else COLOR[kinds[0]]
                out.append(f'<rect x="{rx:.1f}" y="{y - top:.1f}" width="{rw:.1f}" '
                           f'height="{top + bot:.1f}" rx="2" fill="{tint}" '
                           f'fill-opacity="0.16"/>')
                # one rule per condition, stacked, innermost span nearest the text
                for j, k in enumerate(reversed(kinds)):
                    out.append(f'<rect x="{rx:.1f}" y="{y + bot + j * RULE:.1f}" '
                               f'width="{rw:.1f}" height="{RULE}" fill="{COLOR[k]}"/>')
            out.append(f'<text x="{x:.1f}" y="{y}" font-family="{SANS}" font-size="{BODY}" '
                       f'textLength="{w:.1f}" lengthAdjust="spacingAndGlyphs" fill="{INK}" '
                       f'xml:space="preserve">{escape(ltext[a:b])}</text>')
        y += LH

    present, seen = [], set()
    for _, _, c in sorted(spans, key=lambda s: s[0]):
        if c["kind"] not in seen:
            seen.add(c["kind"])
            present.append(c)
    others = [k for k in COLOR if k not in seen]

    y += 14
    out.append(f'<line x1="{PAD}" y1="{y}" x2="{W - PAD}" y2="{y}" stroke="{HAIR}"/>')
    y += 26
    out.append(f'<text x="{PAD}" y="{y}" font-family="{SANS}" font-size="10.5" '
               f'font-weight="600" letter-spacing="1.2" fill="{MUTED}">'
               f'EXTRACTED CRITERIA</text>')

    col_desc = PAD + 240
    for c in present:
        y += 40
        k = c["kind"]
        out.append(f'<rect x="{PAD}" y="{y - 9}" width="10" height="10" rx="2" '
                   f'fill="{COLOR[k]}"/>')
        out.append(f'<text x="{PAD + 20}" y="{y}" font-family="{SANS}" font-size="13" '
                   f'font-weight="600" fill="{HEAD}">{escape(LABEL[k])}</text>')
        out.append(f'<text x="{PAD + 20}" y="{y + 15}" font-family="{FONT}" font-size="10.5" '
                   f'fill="{FAINT}">{escape(k)}</text>')
        out.append(f'<text x="{col_desc}" y="{y}" font-family="{SANS}" font-size="12.5" '
                   f'fill="{MUTED}">{escape(MEANS[k])}</text>')
        chip, _ = pill(col_desc, y + 18, VALUE[k](c), mono)
        out += chip

    # the rest, kept out of the way: a hollow dot, a name, no parsed value
    y += 44
    out.append(f'<text x="{PAD}" y="{y}" font-family="{SANS}" font-size="10.5" '
               f'font-weight="600" letter-spacing="1.2" fill="{FAINT}">'
               f'{len(others)} FIELDS NOT PRESENT IN THIS BLOCK</text>')
    y += 8
    for k in others:
        y += 22
        out.append(f'<circle cx="{PAD + 5}" cy="{y - 4}" r="4" fill="none" '
                   f'stroke="{HAIR}" stroke-width="1.5"/>')
        out.append(f'<text x="{PAD + 20}" y="{y}" font-family="{SANS}" font-size="12.5" '
                   f'fill="{FAINT}">{escape(LABEL[k])}</text>')
        out.append(f'<text x="{col_desc}" y="{y}" font-family="{SANS}" font-size="12.5" '
                   f'fill="{FAINT}">{escape(MEANS[k])}</text>')
    y += PAD

    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{y:.0f}" '
           f'viewBox="0 0 {W} {y:.0f}" role="img" '
           f'aria-label="A Spezialitaetenliste limitation block with each compiled condition '
           f'tinted in the colour of its kind, over a legend naming every kind">'
           f'<rect width="{W}" height="{y:.0f}" rx="10" fill="#ffffff" stroke="{HAIR}"/>'
           + "".join(out) + "</svg>\n")

    dst = pathlib.Path("docs/condition-vocabulary.svg")
    dst.parent.mkdir(exist_ok=True)
    dst.write_text(svg)
    print(f"{dst}  {len(svg)} bytes, {len(spans)} spans, "
          f"{len(present)} extracted, {len(others)} not present")


main()
