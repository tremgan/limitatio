"""Union two compilers: the precise one anchors, the complete one fills in.

Measured on the annotated set, the rules are right 88 per cent of the time and
see a quarter of the conditions; the model sees more and is right one time in
five. Neither dominates, and they fail in different places: the rules emit
nothing at all for four condition kinds, which is exactly where the model has
something to say.

So the rules win every kind they can speak about, and the model is only
consulted for the kinds they cannot. That is deliberately cruder than merging
per condition: a per-condition merge needs a rule for which side to believe
when both fire, and there is no evidence yet to write that rule with.
"""

import argparse
import json
import pathlib


def union(anchor: list[dict], filler: list[dict]) -> list[dict]:
    """Anchor conditions, plus filler conditions of kinds the anchor never emits."""
    spoken = {c["kind"] for c in anchor}
    return anchor + [c for c in filler if c["kind"] not in spoken]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("anchor", type=pathlib.Path, help="the precise compiler's predictions")
    ap.add_argument("filler", type=pathlib.Path, help="the complete compiler's predictions")
    ap.add_argument("--out", type=pathlib.Path, default=pathlib.Path("eval/preds-union.json"))
    a = ap.parse_args()

    A, B = (json.loads(p.read_text()) for p in (a.anchor, a.filler))
    bi = {r["text_hash"]: r["pred"] for r in B["rows"]}
    rows = [
        {**r, "pred": union(r["pred"], bi.get(r["text_hash"], []))}
        for r in A["rows"]
    ]
    meta = {
        "compiler": "union",
        "name": f"union({A['meta']['name']} + {B['meta']['name']})",
        "anchor": A["meta"]["name"],
        "filler": B["meta"]["name"],
        "gold": A["meta"]["gold"],
        "gold_sha256": A["meta"]["gold_sha256"],
    }
    a.out.write_text(json.dumps({"meta": meta, "rows": rows}, ensure_ascii=False, indent=1) + "\n")
    print(f"{len(rows)} blocks, {sum(len(r['pred']) for r in rows)} conditions -> {a.out}")


if __name__ == "__main__":
    main()
