"""Scoreboard for the compiler. Prints a table and writes EVAL.md for CI.

Numbers that need no labels: span violations (must be zero), the share of
blocks yielding a condition, and span coverage. The labelled comparison against
eval/gold.jsonl goes here too once that file exists.
"""

import argparse
import pathlib
from collections import Counter

from proviso_compile import build, pull

ROOT = pathlib.Path(__file__).parent.parent


def main(snapshot: pathlib.Path) -> int:
    lims, stats = build.compile_all(pull.blocks(pull.load(snapshot)))
    withent = [x for x in lims if x.entry and x.entry.of]
    kinds = Counter(c.kind for x in withent for c in x.entry.of)

    rows = [
        ("snapshot", snapshot.name),
        ("blocks in", stats["blocks_in"]),
        ("records (trademark, code, text)", stats["records"]),
        ("distinct texts compiled", stats["distinct_texts"]),
        ("rejected on an unverifiable span", stats["rejected"]),
        ("blocks with >=1 condition", f"{len(withent)} ({len(withent) / stats['records']:.0%})"),
        ("mean span coverage", f"{stats['coverage_mean']:.1%}"),
        ("median span coverage", f"{stats['coverage_median']:.1%}"),
        ("requires cost approval", sum(x.requires_cost_approval for x in lims)),
        ("payment segments routed out", sum(len(x.payment) for x in lims)),
        ("cross-references captured", sum(len(x.cross_refs) for x in lims)),
        ("transmit codes found", sum(bool(x.transmit_code) for x in lims)),
    ]
    violations = stats["rejected"]
    md = ["# Eval\n", "Compiler: `baseline` (rules only). Coverage is measured over condition-routed text.\n", "| metric | value |", "|---|---|"]
    md += [f"| {k} | {v} |" for k, v in rows]
    md += ["", "## Conditions extracted by kind", "", "| kind | n |", "|---|---|"]
    md += [f"| {k} | {v} |" for k, v in kinds.most_common()]
    (ROOT / "EVAL.md").write_text("\n".join(md) + "\n")

    for k, v in rows:
        print(f"{k:32} {v}")
    print("\nby kind:", dict(kinds.most_common()))

    if violations:
        print(f"\nFAIL: {violations} blocks rejected on an unverifiable span")
        return 1
    if len(withent) / stats["records"] < 0.40:
        print("\nFAIL: condition yield regressed below 40%")
        return 1
    return 0


SAMPLE = ROOT / "tests" / "fixtures" / "sl-sample.json.gz"


def _default_snapshot() -> pathlib.Path:
    """A real pull if one is present, otherwise the curated sample, so the gate
    runs in CI without calling the federal API."""
    try:
        return pull.latest(ROOT / "data")
    except FileNotFoundError:
        return SAMPLE


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--snapshot", type=pathlib.Path, default=None)
    a = ap.parse_args()
    raise SystemExit(main(a.snapshot or _default_snapshot()))
