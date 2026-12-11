"""Scoreboard for the compiler. Prints a table and writes EVAL.md for CI.

Numbers that need no labels: span violations (must be zero), the share of
blocks yielding a condition, and span coverage. The labelled comparison against
eval/gold.jsonl goes here too once that file exists.
"""

import argparse
import pathlib
import statistics
from collections import Counter

from proviso import baseline, pull, spans

ROOT = pathlib.Path(__file__).parent.parent


def main(snapshot: pathlib.Path) -> int:
    lims = [baseline.compile_block(b) for b in pull.blocks(pull.load(snapshot))]
    withent = [x for x in lims if x.entry and x.entry.of]
    violations = sum(len(spans.verify(x.entry, x.text)) for x in lims if x.entry)
    cov = [spans.coverage(x.entry, x.text) for x in withent] or [0.0]
    kinds = Counter(c.kind for x in withent for c in x.entry.of)

    rows = [
        ("snapshot", snapshot.name),
        ("limitation blocks", len(lims)),
        ("span violations", violations),
        ("blocks with >=1 condition", f"{len(withent)} ({len(withent) / len(lims):.0%})"),
        ("mean span coverage", f"{statistics.mean(cov):.1%}"),
        ("median span coverage", f"{statistics.median(cov):.1%}"),
        ("requires cost approval", sum(x.requires_cost_approval for x in lims)),
        ("payment segments routed out", sum(len(x.payment) for x in lims)),
        ("cross-references captured", sum(len(x.cross_refs) for x in lims)),
        ("transmit codes found", sum(bool(x.transmit_code) for x in lims)),
    ]
    md = ["# Eval\n", "Compiler: `baseline` (rules only).\n", "| metric | value |", "|---|---|"]
    md += [f"| {k} | {v} |" for k, v in rows]
    md += ["", "## Conditions extracted by kind", "", "| kind | n |", "|---|---|"]
    md += [f"| {k} | {v} |" for k, v in kinds.most_common()]
    (ROOT / "EVAL.md").write_text("\n".join(md) + "\n")

    for k, v in rows:
        print(f"{k:32} {v}")
    print("\nby kind:", dict(kinds.most_common()))

    if violations:
        print(f"\nFAIL: {violations} span violations, the compiler invented conditions")
        return 1
    if len(withent) / len(lims) < 0.40:
        print("\nFAIL: condition yield regressed below 40%")
        return 1
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--snapshot", type=pathlib.Path, default=None)
    a = ap.parse_args()
    raise SystemExit(main(a.snapshot or pull.latest(ROOT / "data")))
