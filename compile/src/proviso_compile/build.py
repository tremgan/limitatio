"""Snapshot to compiled predicates. This is the seam between the two packages.

The serving package never imports anything here. It reads the artifact this
writes, so compiling can run on a cluster with a GPU while serving runs on a
clinic workstation with neither.
"""

import argparse
import json
import pathlib
import statistics

from proviso.schema import Limitatio
from proviso.store import artifact_path

from . import baseline, pull, segment, spans


def compile_all(blocks: list[dict], compiler=baseline.compile_block) -> tuple[list[Limitatio], dict]:
    """Compile every block, rejecting any predicate with an unverifiable span.

    A rejected compile is dropped and counted, never repaired: a span that is
    not in the source means the compiler invented a condition.
    """
    kept: list[Limitatio] = []
    rejected: list[dict] = []
    seen: set[tuple[str | None, str]] = set()
    cov: list[float] = []

    for b in blocks:
        lim = compiler(b)
        key = (lim.indication_code, lim.text)
        if not lim.text or key in seen:
            continue
        seen.add(key)
        if lim.entry:
            bad = spans.verify(lim.entry, lim.text)
            if bad:
                rejected.append(
                    {"trademark": lim.trademark, "code": lim.indication_code, "spans": bad}
                )
                continue
            if lim.entry.of:
                cov.append(spans.coverage(lim.entry, condition_text(b["description"])))
        kept.append(lim)

    withent = [x for x in kept if x.entry and x.entry.of]
    cov = cov or [0.0]
    stats = {
        "blocks_in": len(blocks),
        "distinct": len(seen),
        "compiled": len(kept),
        "rejected": len(rejected),
        "rejected_detail": rejected[:20],
        "with_condition": len(withent),
        "coverage_mean": round(statistics.mean(cov), 4),
        "coverage_median": round(statistics.median(cov), 4),
    }
    return kept, stats


def condition_text(html: str) -> str:
    """The text coverage is measured against: condition-routed segments only.

    Measuring against the whole block counts the price-model and
    cross-reference prose that no condition should ever claim, which
    understated the rules roughly fourfold.
    """
    return " ".join(segment.split_routed(html).get("condition", []))


def write(lims: list[Limitatio], path: pathlib.Path) -> pathlib.Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps([x.model_dump(exclude_none=False) for x in lims], ensure_ascii=False, indent=0),
        encoding="utf-8",
    )
    return path


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--snapshot", type=pathlib.Path, default=None)
    ap.add_argument("--out", type=pathlib.Path, default=None)
    a = ap.parse_args()

    snap = a.snapshot or pull.latest(pull.data_dir())
    month = snap.name.removeprefix("sl-").removesuffix(".json.gz")
    lims, stats = compile_all(pull.blocks(pull.load(snap)))
    out = a.out or artifact_path(month)
    write(lims, out)
    print(f"{snap.name} -> {out.name}")
    for k, v in stats.items():
        if k != "rejected_detail":
            print(f"  {k:18} {v}")


if __name__ == "__main__":
    main()
