"""One auditable record per model call: what went in, what came back, what
survived, and what every stage after it did.

The predictions file holds the end of a chain -- parse and salvage, then
split_partners, negate, graded, dedupe -- so a wrong condition in it cannot be
blamed on anything in particular. It may be the model's, or a guard may have
introduced it, or a guard may simply have failed to catch it. This writes the
whole chain out so each stage can be judged on its own.

Nothing here calls a model. `_conditions` and every guard are pure, so the
stages are replayed from the stored answers; running this again on the same
run gives the same file.

    limitatio-audit eval/preds-dx.json            # finds eval/raw-dx.json
"""

import argparse
import json
import pathlib

from . import dedupe, graded, llm, negate, split_partners

GOLD = pathlib.Path("eval/gold.json")


def _dump(conds) -> list[dict]:
    return [json.loads(c.model_dump_json()) for c in conds]


def stages(conds: list) -> dict:
    """Each guard applied in the pipeline's own order, recorded as it goes.

    The chain is the one `_flat` and `_entry` run, so the last entry is what
    the predictions file holds, minus the structure parser's grouping.
    """
    out, seen = {}, list(conds)
    out["parsed"] = _dump(seen)
    seen = split_partners(seen)
    out["after_split_partners"] = _dump(seen)
    seen = negate(seen)
    out["after_negate"] = _dump(seen)
    seen = graded(seen)
    out["after_graded"] = _dump(seen)
    seen = dedupe(seen)
    out["after_dedupe"] = _dump(seen)
    return out


def build(preds: pathlib.Path, raw: pathlib.Path, gold: pathlib.Path) -> dict:
    blob = json.loads(preds.read_text())
    answers = json.loads(raw.read_text())["answers"]
    g = {b["text_hash"]: b for b in json.loads(gold.read_text())}
    final = {r["text_hash"]: r for r in blob["rows"]}

    by_block: dict[str, list] = {}
    for a in answers:
        by_block.setdefault(a.get("text_hash", "?"), []).append(a)

    blocks = []
    for h, calls in by_block.items():
        parsed_all, records = [], []
        for a in calls:
            # exactly what `_ask`/`_dx` did with this answer, replayed
            if a["pass"] == "diagnosis":
                conds = llm._conditions(a["answer"], model=llm.DxExtracted)
            else:
                conds = llm._conditions(a["answer"], a["unit"].split())
            parsed_all += conds
            records.append({
                "pass": a["pass"],
                "system_prompt": a["pass"],      # the text itself is in `prompts`
                "input": a["unit"],
                "output_raw": a["answer"],
                "parsed": _dump(conds),
                "dropped_by_validation": _count_objects(a["answer"]) - len(conds),
            })
        blocks.append({
            "text_hash": h,
            "trademark": (g.get(h) or {}).get("trademark"),
            "source_text": (g.get(h) or {}).get("text"),
            "calls": records,
            "postprocessing": stages(parsed_all),
            "final_prediction": (final.get(h) or {}).get("pred", []),
            "annotated": (g.get(h) or {}).get("conditions", []),
        })

    return {
        "meta": blob["meta"] | {"raw": str(raw), "calls": len(answers)},
        "prompts": {"clause": llm.SYSTEM, "diagnosis": llm._DX_SYSTEM},
        "blocks": blocks,
    }


def _count_objects(answer: str) -> int:
    """How many condition objects the model actually wrote, well-formed or not."""
    return len(llm._objects(answer))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("preds", type=pathlib.Path)
    ap.add_argument("--raw", type=pathlib.Path, default=None)
    ap.add_argument("--gold", type=pathlib.Path, default=GOLD)
    ap.add_argument("--out", type=pathlib.Path, default=None)
    a = ap.parse_args()

    raw = a.raw or a.preds.with_name(a.preds.name.replace("preds-", "raw-", 1)
                                     if "preds-" in a.preds.name
                                     else f"raw-{a.preds.name}")
    if not raw.exists():
        raise SystemExit(f"no raw answers at {raw}; the run predates llm.RAW")

    doc = build(a.preds, raw, a.gold)
    out = a.out or a.preds.with_name(a.preds.name.replace("preds-", "audit-", 1))
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n")

    calls = sum(len(b["calls"]) for b in doc["blocks"])
    parsed = sum(len(b["postprocessing"]["parsed"]) for b in doc["blocks"])
    kept = sum(len(b["postprocessing"]["after_dedupe"]) for b in doc["blocks"])
    print(f"{len(doc['blocks'])} blocks, {calls} calls -> {out}")
    print(f"  model wrote {parsed} conditions that validated, {kept} survived the guards")


if __name__ == "__main__":
    main()
