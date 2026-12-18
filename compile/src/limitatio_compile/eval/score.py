"""Score a compiler's predictions against the annotated set, and log the run.

Two strictnesses, because they fail differently:

  detection  the kind matches and the spans overlap -> did it notice the clause
  exact      detection, plus the decoded fields and the polarity agree

Intervals come from a cluster bootstrap over blocks, never over conditions:
conditions inside one block share a text, a compiler pass and an annotator, so
resampling them individually reports an interval that is too narrow.
"""

import argparse
import json
import pathlib
import re
from collections import Counter, defaultdict

import numpy as np
import scipy.stats
from limitatio_core.evaluate import report
from limitatio_core.schema import AllOf, Case, Node
from pydantic import TypeAdapter

from .. import spans

NODE = TypeAdapter(Node)
GOLD = pathlib.Path("eval/gold.json")
CASES = pathlib.Path("eval/cases")


def overlap(a: str, b: str) -> bool:
    a, b = spans.norm(a), spans.norm(b)
    return a in b or b in a


def fields_agree(p: dict, g: dict) -> bool:
    # Polarity is part of the claim, not a detail: asserting a drug must be
    # co-administered when the text forbids it is the worst available error.
    if bool(p.get("negated")) != bool(g.get("negated")):
        return False
    k = p["kind"]
    if k == "age":
        return p.get("min_years") == g.get("min_years") and p.get("max_years") == g.get("max_years")
    if k == "prior_therapy":
        # The count is part of the claim: "mindestens zwei Therapien" and "nach
        # einer vorangegangenen Therapie" name the same drugs and different
        # bounds. Names agree loosely, bounds exactly.
        if p.get("min_count") != g.get("min_count") or p.get("max_count") != g.get("max_count"):
            return False
        pa = {_key(x) for x in p.get("any_of") or []}
        ga = {_key(x) for x in g.get("any_of") or []}
        if not pa and not ga:
            return True  # a count-only condition, and the bounds already agree
        return bool(pa & ga) or any(x in y or y in x for x in pa for y in ga)
    if k == "dose_ceiling":
        # compare the rate, so "600 mg alle zwei Wochen" and "300 mg wöchentlich"
        # agree and a unit disagreement over the same rate is not a miss
        pr_, gr = _rate(p), _rate(g)
        if pr_ is not None and gr is not None:
            return abs(pr_ - gr) < 1e-6
        return abs((p.get("mg") or 0) - (g.get("mg") or 0)) < 1e-6 and p.get("per") == g.get("per")
    if k == "lab_value":
        return (
            _loose(p.get("analyte"), g.get("analyte"))
            and p.get("op") == g.get("op")
            and abs((p.get("value") or 0) - (g.get("value") or 0)) < 1e-6
        )
    if k == "combination_partner":
        return (p.get("partner") or "").lower() == (g.get("partner") or "").lower()
    if k == "severity":
        # free text, so "NYHA III und IV" and "NYHA III-IV" are the same claim
        return _loose(p.get("level"), g.get("level"))
    pa = {_key(x) for x in p.get("any_of") or []}
    ga = {_key(x) for x in g.get("any_of") or []}
    return bool(pa & ga) or any(x in y or y in x for x in pa for y in ga)


PER_DAYS = {"day": 1.0, "week": 7.0, "month": 30.0}


def _rate(c: dict) -> float | None:
    per = c.get("per")
    return (c.get("mg") or 0) / (PER_DAYS[per] * (c.get("per_n") or 1)) if per in PER_DAYS else None


# German inflects the adjective and the noun for case, so the same claim is
# written four ways: "multiplem Myelom" in the dative the text uses,
# "multiples Myelom" in the nominative an annotator tidies to. Neither is
# wrong and neither contains the other, so exact and substring comparison both
# scored them as a miss -- four of the annotated conditions. Stripping the
# ending is crude next to a real lemmatiser, and it is applied to both sides,
# so an over-stem cancels out.
#
# KNOWN HAZARD, and it predates this: containment makes "Hodgkin-Lymphom"
# match "Non-Hodgkin-Lymphom", which are different diseases. Containment is
# needed for "Akne" against "Akneformen", so tightening it is a separate
# change with its own measurement.
_ENDING = re.compile(r"(?:e[mnrs]|es|er|em|en|e|s|n)$")


def _key(s: str) -> str:
    """Token-wise, ending-stripped. Short words are left alone: an ending is
    most of a four-letter word."""
    return " ".join(_ENDING.sub("", w) if len(w) > 5 else w
                    for w in re.findall(r"\w+", spans.norm(s)))


def _loose(a: str | None, b: str | None) -> bool:
    """Containment over stems: the register and the case differ between an
    annotator who tidies and a model that copies, and neither is wrong."""
    x, y = _key(a or ""), _key(b or "")
    if not x or not y:
        return x == y
    return x in y or y in x


def match(pred: list[dict], gold: list[dict], strict: bool) -> list[tuple[int, int]]:
    """Greedy one-to-one inside a block. A gold condition is claimed once.

    Greedy and not `scipy.optimize.linear_sum_assignment`, which solves this
    optimally: measured over every run on the annotated set, both strictnesses,
    the two agree on every block and every count. Building a cost matrix to get
    the same answer is more code, so the loop stays until a block is found where
    it loses a pair.
    """
    used, pairs = set(), []
    for i, p in enumerate(pred):
        for j, g in enumerate(gold):
            if j in used or p["kind"] != g["kind"] or not overlap(p["span"], g["span"]):
                continue
            if strict and not fields_agree(p, g):
                continue
            used.add(j)
            pairs.append((i, j))
            break
    return pairs


def _pr(tp: int, npred: int, ngold: int) -> tuple[float, float]:
    return (tp / npred if npred else 0.0), (tp / ngold if ngold else 0.0)


def _f1(p: float, r: float) -> float:
    return 0.0 if p + r == 0 else 2 * p * r / (p + r)


def _div(a, b):
    """a / b, with 0 where b is 0. A resample can miss every predicted
    condition, and that draw is a precision of zero, not a nan to drop."""
    return np.divide(a, b, out=np.zeros_like(a, dtype=float), where=b > 0)


def _metrics(tp, npred, ngold, axis):
    """Micro-averaged precision, recall and F1 from counts summed over blocks.

    The statistic is a ratio of sums, not a mean of ratios: a block with ten
    conditions should weigh ten times one with a single condition.
    """
    tp, npred, ngold = (np.sum(x, axis=axis) for x in (tp, npred, ngold))
    p, r = _div(tp, npred), _div(tp, ngold)
    return p, r, _div(2 * p * r, p + r)


#: Which of `_metrics` each name selects, for the one-statistic-per-call that
#: `scipy.stats.bootstrap` expects.
_PICK = {"precision": 0, "recall": 1, "f1": 2}


def bootstrap(per_block: list[tuple[int, int, int]], n: int = 10000, seed: int = 0) -> dict:
    """Percentile intervals from a cluster bootstrap over blocks.

    `paired=True` is what makes it a *cluster* bootstrap: scipy resamples one
    set of block indices and applies it to all three count arrays, so a block
    enters a draw with its true positives, its predictions and its labels
    together. Resampling conditions individually would report an interval that
    is too narrow, since conditions inside one block share a text, a compiler
    pass and an annotator.
    """
    data = tuple(np.asarray(c, dtype=float) for c in zip(*per_block, strict=True))
    out = {}
    for name, i in _PICK.items():
        ci = scipy.stats.bootstrap(
            data, lambda *d, axis, _i=i: _metrics(*d, axis=axis)[_i],
            paired=True, vectorized=True, n_resamples=n, method="percentile",
            confidence_level=0.95, rng=np.random.default_rng(seed),
        ).confidence_interval
        out[f"{name}_lo"], out[f"{name}_hi"] = ci.low, ci.high
    return out


def flat(preds: list[dict]) -> list[dict]:
    """A disjunction scored by its members. Whether grouping them was right is
    what the case verdicts answer, not the per-condition counts."""
    out = []
    for c in preds:
        out.extend(c["of"]) if c.get("kind") == "any_of" else out.append(c)
    return out


def paired(a: list[tuple[list, list]], b: list[tuple[list, list]], strict: bool,
           n: int = 10000, seed: int = 0) -> dict:
    """Is b better than a, on the same blocks?

    Comparing two intervals is the wrong test: per-block variance appears in
    both and swamps the difference. Resampling the same blocks for both and
    taking the difference inside each draw cancels it. An interval on the
    difference that excludes zero is a result; two overlapping intervals are
    not evidence of anything.
    """
    rows = []
    for (pa, g), (pb, _) in zip(a, b, strict=True):
        ma, mb = match(pa, g, strict), match(pb, g, strict)
        rows.append((len(ma), len(pa), len(g), len(mb), len(pb), len(g)))

    data = tuple(np.asarray(c, dtype=float) for c in zip(*rows, strict=True))

    def delta(*d, axis, _i):
        """b's metric minus a's, inside one draw."""
        return _metrics(*d[3:], axis=axis)[_i] - _metrics(*d[:3], axis=axis)[_i]

    res = {}
    for name, i in _PICK.items():
        boot = scipy.stats.bootstrap(
            data, lambda *d, axis, _i=i: delta(*d, axis=axis, _i=_i),
            paired=True, vectorized=True, n_resamples=n, method="percentile",
            confidence_level=0.95, rng=np.random.default_rng(seed),
        )
        lo, hi = boot.confidence_interval
        # the observed difference, not the bootstrap mean: the resamples are
        # there to put an interval around the estimate, not to replace it
        res[name] = {"delta": float(delta(*data, axis=0, _i=i)), "lo": lo, "hi": hi,
                     "decisive": lo > 0 or hi < 0}
    return res


def conditions(pairs: list[tuple[list, list]], strict: bool) -> dict:
    kind = defaultdict(lambda: [0, 0, 0])
    per_block = []
    for pred, gold in pairs:
        m = match(pred, gold, strict)
        for k, n in Counter(pred[i]["kind"] for i, _ in m).items():
            kind[k][0] += n
        for p in pred:
            kind[p["kind"]][1] += 1
        for g in gold:
            kind[g["kind"]][2] += 1
        per_block.append((len(m), len(pred), len(gold)))
    tp, npred, ngold = (sum(v[i] for v in kind.values()) for i in range(3))
    p, r = _pr(tp, npred, ngold)
    # Blocks where *every* annotated condition was matched, over the blocks that
    # carry one. The unit a predicate is used in is the block, not the condition:
    # a reader who has to re-read the prose because one clause is missing got
    # nothing from the other four, so per-condition recall compounds into this.
    #
    # Over the condition-bearing blocks only. Counting all 50 let the three empty
    # ones read as blocks where every annotated condition was found, which is the
    # only reason the rules ever scored above zero here while completing none.
    withgold = [(m, g) for m, _, g in per_block if g]
    complete = sum(1 for m, g in withgold if m == g)
    return {"precision": p, "recall": r, "f1": _f1(p, r), "tp": tp,
            "n_pred": npred, "n_gold": ngold, "by_kind": dict(kind),
            "safe": complete / len(withgold) if withgold else 0.0,
            "safe_complete": complete, "safe_blocks": len(withgold),
            **bootstrap(per_block)}


def cases(by_hash: dict[str, list[dict]], d: pathlib.Path = CASES) -> dict:
    """End-to-end: a case written from the prose against the compiled predicate.

    A compiler that drops a clause reports `satisfied` on a case the text
    refuses, which no span check can see. That count is the one to watch.
    """
    n = ok = false_pass = 0
    unscored = []
    for f in sorted(d.glob("*.json")):
        c = json.loads(f.read_text())
        pred = by_hash.get(c.get("text_hash") or "")
        if pred is None:
            # The run never compiled this block, so the case cannot be scored.
            # Counted and named rather than skipped: silence here reads exactly
            # like agreement, and `cabometyx_post_io` sat unscored behind a
            # reported "20 cases" for as long as the count was taken from the
            # cases that happened to resolve.
            unscored.append(f.stem)
            continue
        conds = [NODE.validate_python(x) for x in pred]
        node = AllOf(of=conds) if conds else None
        # A compiler that extracted nothing knows nothing, so an empty predicate
        # is `unknown`, not `satisfied`. Scoring it as satisfied counted "found
        # no conditions" as "said the case qualifies", which handed a free pass
        # to the compiler that reads the least: eight of the baseline's twelve
        # silent approvals were empty predicates rather than wrong ones. It is
        # also what the serving tier already does -- `api.py` skips a block with
        # no entry rather than reporting on it -- so this makes the eval agree
        # with the product.
        v = "unknown" if node is None else report(node, Case(**c["case"]))["verdict"]
        n += 1
        ok += v == c["expected"]
        false_pass += v == "satisfied" and c["expected"] != "satisfied"
    return {"n": n, "agree": ok, "agreement": ok / n if n else 0.0, "false_pass": false_pass,
            "unscored": len(unscored), "unscored_cases": unscored}


def log(meta: dict, det: dict, exa: dict, case: dict, preds: pathlib.Path) -> str | None:
    """One MLflow run per compiler. Skipped silently if mlflow is absent, so the
    scorer still works on a cluster where it was not installed."""
    try:
        import mlflow
    except ImportError:
        return None
    # No tracking URI is set here: MLflow 3 defaults to sqlite at ./mlflow.db,
    # which needs no server and works on a cluster with no outbound network.
    # MLFLOW_TRACKING_URI overrides it when a real server exists.
    mlflow.set_experiment("limitatio-compile")
    with mlflow.start_run(run_name=meta["name"]) as run:
        mlflow.log_params(meta)
        for label, m in (("detection", det), ("exact", exa)):
            mlflow.log_metrics({f"{label}_{k}": v for k, v in m.items() if isinstance(v, (int, float))})
            for kind, (tp, npred, ngold) in m["by_kind"].items():
                p, r = _pr(tp, npred, ngold)
                mlflow.log_metrics({f"{label}_{kind}_precision": p, f"{label}_{kind}_recall": r,
                                    f"{label}_{kind}_n_gold": ngold})
        mlflow.log_metrics({f"case_{k}": v for k, v in case.items()})
        mlflow.log_artifact(str(preds))
        return run.info.run_id


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("preds", type=pathlib.Path)
    ap.add_argument("--gold", type=pathlib.Path, default=GOLD)
    ap.add_argument("--against", type=pathlib.Path, default=None,
                    help="a second predictions file, compared on the same blocks")
    ap.add_argument("--no-mlflow", action="store_true")
    a = ap.parse_args()

    blob = json.loads(a.preds.read_text())
    gold = {r["text_hash"]: r for r in json.loads(a.gold.read_text())}
    pairs, by_hash = [], {}
    for row in blob["rows"]:
        g = gold.get(row["text_hash"])
        if g is None:
            continue
        pairs.append((flat(row["pred"]), g["conditions"]))
        by_hash[row["text_hash"]] = row["pred"]

    if a.against:
        other = json.loads(a.against.read_text())
        obi = {r["text_hash"]: flat(r["pred"]) for r in other["rows"]}
        base = [(obi.get(r["text_hash"], []), gold[r["text_hash"]]["conditions"])
                for r in blob["rows"] if r["text_hash"] in gold]
        print(f"{other['meta']['name']}\n  vs\n{blob['meta']['name']}\n")
        for label, strict in (("DETECTION", False), ("EXACT", True)):
            res = paired(base, pairs, strict)
            print(f"== {label}, difference over the same blocks")
            for k, d in res.items():
                mark = "  <- excludes zero" if d["decisive"] else ""
                print(f"   {k:10} {d['delta']:+6.1%}  [{d['lo']:+.1%}, {d['hi']:+.1%}]{mark}")
            print()
        return

    det = conditions(pairs, strict=False)
    exa = conditions(pairs, strict=True)
    cas = cases(by_hash)

    print(f"{blob['meta']['name']}   {len(pairs)} blocks, "
          f"{det['n_gold']} annotated conditions, {det['n_pred']} predicted\n")
    for label, m in (("DETECTION", det), ("EXACT", exa)):
        print(f"== {label}")
        print(f"   precision {m['precision']:6.1%}  [{m['precision_lo']:.1%}, {m['precision_hi']:.1%}]")
        print(f"   recall    {m['recall']:6.1%}  [{m['recall_lo']:.1%}, {m['recall_hi']:.1%}]")
        print(f"   F1        {m['f1']:6.1%}  [{m['f1_lo']:.1%}, {m['f1_hi']:.1%}]")
        print(f"   safe      {m['safe']:6.1%}  {m['safe_complete']}/{m['safe_blocks']} blocks "
              f"with every annotated condition detected")
        print(f"   {'kind':22} {'tp':>3} {'pred':>5} {'gold':>5}   {'P':>6} {'R':>6}")
        for k in sorted(m["by_kind"], key=lambda k: -m["by_kind"][k][2]):
            tp, npred, ngold = m["by_kind"][k]
            p, r = _pr(tp, npred, ngold)
            print(f"   {k:22} {tp:3} {npred:5} {ngold:5}   {p:6.1%} {r:6.1%}")
        print()
    print(f"== CASES  {cas['agree']}/{cas['n']} agree with the prose "
          f"({cas['agreement']:.0%}), {cas['false_pass']} silent approvals"
          + (f", {cas['unscored']} unscored: {', '.join(cas['unscored_cases'])}"
             if cas["unscored"] else ""))

    if not a.no_mlflow:
        rid = log(blob["meta"], det, exa, cas, a.preds)
        print(f"\nmlflow run {rid}" if rid else "\nmlflow not installed, nothing logged")


if __name__ == "__main__":
    main()
