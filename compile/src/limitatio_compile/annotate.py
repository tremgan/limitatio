"""Build a Label Studio project for reviewing `eval/gold.json`.

The gold set was written by a model and never checked. Reviewed block by block
it came back roughly half an annotation: 144 conditions present, ~124 missing,
28 wrong. Every number scored against it -- recall most of all, and the silent
approval count worst of all, since exclusions are the least-labelled kind -- is
measuring the annotation as much as the compiler. So the labels have to be
fixed before anything else is worth tuning, and that is a job for a person with
a highlighter, not another model.

Two things this writes.

`config.xml` is the labelling interface: one `Label` per condition kind, and
per-region fields that appear only for the kind selected, because `age` carries
min/max years and `lab_value` carries analyte/op/value/unit and showing both at
once is how an annotator mis-files one as the other.

`tasks.json` is one task per block, carrying *two* sets of pre-annotations: the
current gold, and the compiler's own output. Reviewing a diff is far faster
than annotating 8,000 characters of Soliris cold, and showing both side by side
is the only way to see what the gold is missing -- which is the defect that
matters most here.

Label Studio itself is not a dependency. This writes the files; the tool is run
separately, which keeps a Django application out of the compile distribution.

    uv run limitatio-annotate
    uvx label-studio start      # then create a project and import both files
"""

import argparse
import json
import pathlib
from xml.sax.saxutils import quoteattr

GOLD = pathlib.Path("eval/gold.json")

#: The figure's palette, so a highlight in Label Studio and a highlight in
#: docs/condition-vocabulary.svg mean the same thing.
COLOR = {
    "diagnosis": "#2563EB", "combination_partner": "#EA580C", "age": "#7C3AED",
    "line_of_therapy": "#E11D48", "prior_therapy": "#059669", "severity": "#DC2626",
    "dose_ceiling": "#C026D3", "risk_profile": "#0891B2", "lab_value": "#4F46E5",
    "prescriber_specialty": "#0D9488",
}
#: Which fields each kind carries. Shown only when that kind is the selected
#: region, so the form is never longer than the condition needs.
FIELDS = {
    "any_of": "diagnosis,prior_therapy,prescriber_specialty,risk_profile",
    "min_years": "age", "max_years": "age",
    "level": "severity",
    "min_line": "line_of_therapy", "max_line": "line_of_therapy",
    "partner": "combination_partner",
    "mg": "dose_ceiling", "per_n": "dose_ceiling",
    "analyte": "lab_value", "value": "lab_value", "unit": "lab_value",
}
CHOICES = {
    "outcome": ("prior_therapy", ["failed", "intolerant", "either"]),
    "per": ("dose_ceiling", ["day", "week", "month", "administration"]),
    "op": ("lab_value", ["<", "<=", ">", ">=", "=="]),
}


def config() -> str:
    labels = "\n    ".join(
        f'<Label value="{k}" background="{c}"/>' for k, c in COLOR.items())
    texts = "\n  ".join(
        f'<TextArea name="{f}" toName="text" perRegion="true" editable="true" '
        f'rows="1" placeholder="{f}" visibleWhen="region-selected" '
        f'whenLabelValue="{kinds}"/>'
        for f, kinds in FIELDS.items())
    choices = "\n  ".join(
        f'<Choices name="{f}" toName="text" perRegion="true" choice="single" '
        f'visibleWhen="region-selected" whenLabelValue="{kind}">'
        # the lab_value operators are "<" and "<=", which an XML attribute
        # cannot carry raw -- quoteattr escapes them and adds the quotes
        + "".join(f"<Choice value={quoteattr(v)}/>" for v in vals) + "</Choices>"
        for f, (kind, vals) in CHOICES.items())
    return f"""<View>
  <Header value="$trademark  $indication_code"/>
  <Text name="text" value="$text"/>
  <Labels name="kind" toName="text" showInline="true">
    {labels}
  </Labels>
  <!-- the flag the whole product turns on: set it when the text FORBIDS -->
  <Choices name="negated" toName="text" perRegion="true" choice="multiple"
           visibleWhen="region-selected">
    <Choice value="negated" background="#DC2626"/>
  </Choices>
  {choices}
  {texts}
</View>
"""


def _regions(conds: list[dict], text: str) -> list[dict]:
    """Conditions as Label Studio regions, keyed by character offset.

    A condition whose span is not in the text is dropped rather than placed
    approximately: a region at the wrong offset is worse than none, because the
    reviewer would be correcting a quotation that was never there.
    """
    out = []
    for i, c in enumerate(conds):
        at = text.find(c.get("span") or "")
        if at < 0:
            continue
        rid = f"r{i}"
        box = {"start": at, "end": at + len(c["span"]), "text": c["span"]}
        out.append({"id": rid, "from_name": "kind", "to_name": "text",
                    "type": "labels", "value": box | {"labels": [c["kind"]]}})
        if c.get("negated"):
            out.append({"id": rid, "from_name": "negated", "to_name": "text",
                        "type": "choices", "value": box | {"choices": ["negated"]}})
        for f, kinds in FIELDS.items():
            if c["kind"] not in kinds.split(",") or c.get(f) in (None, [], ""):
                continue
            v = c[f]
            v = ", ".join(map(str, v)) if isinstance(v, list) else str(v)
            out.append({"id": rid, "from_name": f, "to_name": "text",
                        "type": "textarea", "value": box | {"text": [v]}})
        for f, (kind, _) in CHOICES.items():
            if c["kind"] == kind and c.get(f):
                out.append({"id": rid, "from_name": f, "to_name": "text",
                            "type": "choices", "value": box | {"choices": [str(c[f])]}})
    return out


def tasks(gold: list[dict], preds: dict[str, list[dict]]) -> list[dict]:
    out = []
    for b in gold:
        predictions = [{"model_version": "gold-v1", "result": _regions(b["conditions"], b["text"])}]
        for name, rows in preds.items():
            row = rows.get(b["text_hash"])
            if row:
                flat = [c for p in row["pred"]
                        for c in ([p] if p.get("kind") != "any_of" else p["of"])]
                predictions.append({"model_version": name,
                                    "result": _regions(flat, b["text"])})
        out.append({"data": {"text": b["text"], "trademark": b["trademark"],
                             "indication_code": b["indication_code"],
                             "text_hash": b["text_hash"]},
                    "predictions": predictions})
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--gold", type=pathlib.Path, default=GOLD)
    ap.add_argument("--preds", type=pathlib.Path, nargs="*", default=[],
                    help="predictions files to offer as a second opinion")
    ap.add_argument("--out", type=pathlib.Path, default=pathlib.Path("eval/labelstudio"))
    a = ap.parse_args()

    gold = json.loads(a.gold.read_text())
    preds = {}
    for p in a.preds:
        if p.exists():
            preds[p.stem.replace("preds-", "")] = {
                r["text_hash"]: r for r in json.loads(p.read_text())["rows"]}

    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / "config.xml").write_text(config())
    t = tasks(gold, preds)
    (a.out / "tasks.json").write_text(json.dumps(t, ensure_ascii=False, indent=1) + "\n")

    n = sum(len(p["result"]) for x in t for p in x["predictions"])
    print(f"{a.out}/config.xml   {len(COLOR)} kinds")
    print(f"{a.out}/tasks.json   {len(t)} blocks, "
          f"{len(preds) + 1} pre-annotation sets, {n} regions")
    for name in ["gold-v1", *preds]:
        c = sum(len([r for r in p["result"] if r["type"] == "labels"])
                for x in t for p in x["predictions"] if p["model_version"] == name)
        print(f"   {name:24} {c} spans")


if __name__ == "__main__":
    main()
