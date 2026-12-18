"""Run a compiler over the annotated set and write its predictions.

Separate from scoring because this is the half that needs a GPU. Both compilers
read the annotation file and nothing else -- the rules the condition-routed
segments stored in it, the model the whole block text -- so no snapshot and no
database are needed here, and both see the same text the deployed path hands
them.
"""

import argparse
import concurrent.futures
import datetime as dt
import hashlib
import json
import pathlib

from ..compiler import llm, rules
from ..compiler.guards import chain

GOLD = pathlib.Path("eval/gold.json")


def _dump(conds) -> list[dict]:
    return [json.loads(c.model_dump_json()) for c in conds]


def _one_block(r: dict, compiler: str) -> dict:
    if compiler == "llm":
        # names the block for `llm._record`, so every answer this thread
        # provokes is tagged without threading the hash through `_entry`
        llm.set_block(r["text_hash"])
        # The segments rejoined on the author's line breaks, which is the string
        # `MARKUP.lines` hands the deployed path. `r["text"]` is the collapsed
        # form and runs two sentences together at every break, so scoring it
        # would measure a prompt production never sends. The spans still
        # verify against `text`: `spans.norm` flattens whitespace first.
        entry = llm._entry("\n".join(s["text"] for s in r["segments"]))
        conds = entry.of if entry else []
    else:
        segs = [s["text"] for s in r["segments"] if s["route"] == "condition"]
        conds = chain([c for s in segs for c in rules.conditions(s)])
    return {"text_hash": r["text_hash"], "trademark": r["trademark"],
            "indication_code": r["indication_code"], "pred": _dump(conds)}


def predict(rows: list[dict], compiler: str) -> list[dict]:
    """Blocks in parallel, answers in the order asked.

    `executor.map` preserves order, so the predictions file does not depend on
    which block happened to finish first.
    """
    if compiler != "llm" or llm.BLOCKS <= 1:
        return [_one_block(r, compiler) for r in rows]
    with concurrent.futures.ThreadPoolExecutor(max_workers=llm.BLOCKS) as pool:
        return list(pool.map(lambda r: _one_block(r, compiler), rows))


def meta(compiler: str, gold: pathlib.Path) -> dict:
    """Everything needed to reproduce the run, in the file itself."""
    m = {
        "compiler": compiler,
        "name": llm.NAME if compiler == "llm" else rules.NAME,
        "gold": str(gold),
        "gold_sha256": hashlib.sha256(gold.read_bytes()).hexdigest()[:16],
        "run_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
    }
    if compiler == "llm":
        m |= {"model": llm.MODEL, "endpoint": llm.BASE_URL, "temperature": 0, "seed": 0, "max_tokens": llm.OUT,
              "run": llm.RUN, "dx_block": llm.DX_BLOCK,
              "backend": llm.BACKEND,
              "prompt": llm.PROMPT or "built-in",
              "prompt_sha256": hashlib.sha256(llm.SYSTEM.encode()).hexdigest()[:16]}
    return m


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--compiler", choices=("rules", "llm"), default="llm")
    ap.add_argument("--gold", type=pathlib.Path, default=GOLD)
    ap.add_argument("--out", type=pathlib.Path, default=None)
    ap.add_argument("--only", default=None, help="substring of the trademark, to iterate on one block")
    a = ap.parse_args()

    rows = json.loads(a.gold.read_text())
    if a.only:
        rows = [r for r in rows if a.only.lower() in r["trademark"].lower()]
    m = meta(a.compiler, a.gold)
    # The resolved settings in the job log, so the output says which
    # [run.<name>] produced it without opening the predictions file.
    print(" ".join(f"{k}={v}" for k, v in m.items() if k != "gold_sha256"), flush=True)
    preds = predict(rows, a.compiler)
    m["only"] = a.only or "all"
    # What the run lost, by cause, because a file that reports none of it reads
    # as a run that lost nothing. `truncated` is the output budget: the tail was
    # cut and the conditions before the cut are kept. `rejected` is a complete
    # answer the contract refused, which calls for a narrower grammar rather
    # than a bigger budget. `failed` is a call that raised and returned nothing,
    # which only the pydantic_ai backend produces -- see `llm.FAILED`, and do
    # not compare two backends on recall without reading all three.
    m["truncated"] = llm.TRUNCATED
    m["rejected"] = llm.REJECTED
    m["failed"] = llm.FAILED
    out = a.out or pathlib.Path(f"eval/preds-{m['name'].replace('/', '_').replace(':', '-')}.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"meta": m, "rows": preds}, ensure_ascii=False, indent=1) + "\n")
    print(f"{len(preds)} blocks, {sum(len(p['pred']) for p in preds)} conditions -> {out}")

    # The answers as they arrived, beside the predicates they became. Kept in
    # its own file because scoring never needs it and it is several times the
    # size, but without it no error can be attributed to a stage.
    if a.compiler == "llm" and llm.RAW:
        # `--out something.json` has no "preds-" to swap, and replacing
        # nothing writes the answers straight over the predictions
        raw_out = out.with_name(out.name.replace("preds-", "raw-", 1)
                                if "preds-" in out.name else f"raw-{out.name}")
        raw_out.write_text(json.dumps({"meta": m, "answers": llm.RAW},
                                      ensure_ascii=False, indent=1) + "\n")
        print(f"{len(llm.RAW)} raw answers -> {raw_out}")


if __name__ == "__main__":
    main()
