"""Scoreboard for the compiler. Prints a table and writes EVAL.md for CI.

Numbers that need no labels: span violations (must be zero), the share of
blocks yielding a condition, and span coverage. The labelled comparison against
eval/gold.jsonl goes here too once that file exists.

Paths are relative to the working directory, like LIMITATIO_DATA, so this reads
the same from a checkout and from the wheel in the compile container.
"""

import argparse
import pathlib
from collections import Counter

from .. import pull
from ..main import compile_all

# The curated sample, so the gate runs in CI without calling the federal API.
SAMPLE = pathlib.Path("tests/fixtures/sl-sample.json.gz")


def run(snapshot: pathlib.Path) -> int:
    lims, stats = compile_all(pull.blocks(pull.load(snapshot)))
    withent = [x for x in lims if x.entry and x.entry.of]
    kinds = Counter(c.kind for x in withent for c in x.entry.of)

    rows = [
        ("snapshot", snapshot.name),
        ("blocks in", stats["blocks_in"]),
        ("records (trademark, code, text)", stats["records"]),
        ("distinct texts compiled", stats["distinct_texts"]),
        ("rejected on an unverifiable span", stats["rejected"]),
        ("predicates no patient can satisfy", stats["unsatisfiable"]),
        ("conditions dropped by a vocabulary", sum(stats["guard_drops"].values())),
        ("blocks with >=1 condition", f"{len(withent)} ({len(withent) / stats['records']:.0%})"),
        ("mean span coverage", f"{stats['coverage_mean']:.1%}"),
        ("median span coverage", f"{stats['coverage_median']:.1%}"),
        ("requires cost approval", sum(x.requires_cost_approval for x in lims)),
        ("payment segments routed out", sum(len(x.payment) for x in lims)),
        ("cross-references captured", sum(len(x.cross_refs) for x in lims)),
        ("transmit codes found", sum(bool(x.transmit_code) for x in lims)),
    ]
    violations = stats["rejected"]
    md = ["# Eval\n", "Compiler: `rules` (no model). Coverage is measured over the whole block.\n", "| metric | value |", "|---|---|"]
    md += [f"| {k} | {v} |" for k, v in rows]
    md += ["", "## Conditions extracted by kind", "", "| kind | n |", "|---|---|"]
    md += [f"| {k} | {v} |" for k, v in kinds.most_common()]
    pathlib.Path("EVAL.md").write_text("\n".join(md) + "\n")

    for k, v in rows:
        print(f"{k:32} {v}")
    print("\nby kind:", dict(kinds.most_common()))

    if stats["unsatisfiable_detail"]:
        print("\npredicates no patient can satisfy:")
        for row in stats["unsatisfiable_detail"]:
            print(f"  {row['trademark']} {row['indication_code']}: {'; '.join(row['why'])}")

    if violations:
        print(f"\nFAIL: {violations} blocks rejected on an unverifiable span")
        return 1
    # Reported rather than gated, for now. Three of these are a disjunction in
    # the prose flattened into a conjunction -- two alternative indications in
    # one block -- which is decisions.md 10 and not a compiler bug to fix under
    # a gate. Gate it once that convention is settled.
    if stats["unsatisfiable"] > len(withent) * 0.02:
        print(f"\nFAIL: {stats['unsatisfiable']} predicates refuse every patient, over 2% of the corpus")
        return 1
    if len(withent) / stats["records"] < 0.40:
        print("\nFAIL: condition yield regressed below 40%")
        return 1
    return 0


def _default_snapshot() -> pathlib.Path:
    """A real pull if one is present, otherwise the sample."""
    try:
        return pull.latest(pull.data_dir())
    except FileNotFoundError:
        return SAMPLE


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--snapshot", type=pathlib.Path, default=None)
    a = ap.parse_args()
    raise SystemExit(run(a.snapshot or _default_snapshot()))


if __name__ == "__main__":
    main()
