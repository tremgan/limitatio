"""Snapshot to compiled predicates. This is the seam between the two packages.

The serving package never imports anything here. It reads the artifact this
writes, so compiling can run on a cluster with a GPU while serving runs on a
clinic workstation with neither.
"""

import argparse
import pathlib
import statistics

from proviso.schema import Limitatio
from proviso.store import artifact_path

from . import baseline, lake, pull, segment, spans


def compile_all(blocks: list[dict], compiler=baseline.compile_block) -> tuple[list[Limitatio], dict]:
    """Compile every block, rejecting any predicate with an unverifiable span.

    One record per (trademark, indication code, text), which is the grain
    serving needs: 52 rule texts are shared verbatim between a brand and its
    generics with no indication code to separate them, so deduplicating on the
    text alone loses the generic entirely.

    Distinct texts are compiled once and reused, since that is the unit of work
    and the expensive one when a model is doing it.

    A rejected compile is dropped and counted, never repaired: a span that is
    not in the source means the compiler invented a condition.
    """
    kept: list[Limitatio] = []
    rejected: list[dict] = []
    seen: set[tuple[str, str | None, str]] = set()
    by_text: dict[str, Limitatio | None] = {}
    cov: list[float] = []

    for b in blocks:
        code = b.get("indication_code") or None
        text = segment.plain(b.get("description") or "")
        if not text:
            continue
        key = (b.get("trademark") or "", code, text)
        if key in seen:
            continue
        seen.add(key)

        if text not in by_text:
            lim = compiler(b)
            bad = spans.verify(lim.entry, lim.text) if lim.entry else []
            if bad:
                by_text[text] = None
                rejected.append(
                    {"trademark": lim.trademark, "code": lim.indication_code, "spans": bad}
                )
            else:
                by_text[text] = lim
                if lim.entry and lim.entry.of:
                    cov.append(spans.coverage(lim.entry, condition_text(b["description"])))
        template = by_text[text]
        if template is None:
            continue
        kept.append(
            template.model_copy(
                update={"trademark": b.get("trademark") or "", "indication_code": code}
            )
        )

    withent = [x for x in kept if x.entry and x.entry.of]
    cov = cov or [0.0]
    stats = {
        "blocks_in": len(blocks),
        "records": len(kept),
        "distinct_texts": len(by_text),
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


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--snapshot", type=pathlib.Path, default=None)
    ap.add_argument("--out", type=pathlib.Path, default=None)
    ap.add_argument(
        "--no-lake", action="store_true", help="skip the Delta table, write only the export"
    )
    a = ap.parse_args()

    snap = a.snapshot or pull.latest(pull.data_dir())
    month = snap.name.removeprefix("sl-").removesuffix(".json.gz")
    blocks = pull.blocks(pull.load(snap))
    lims, stats = compile_all(blocks)

    if not a.no_lake:
        stats["raw_version"] = lake.upsert_raw(blocks, month=month)
        stats["lake_version"] = lake.upsert(
            lake.to_rows(lims, month=month, compiler="baseline")
        )
        stats["lake_uri"] = lake.lake_uri()

    out = a.out or artifact_path(month)
    lake.export(lims, out)
    print(f"{snap.name} -> {out.name}")
    for k, v in stats.items():
        if k != "rejected_detail":
            print(f"  {k:18} {v}")


if __name__ == "__main__":
    main()
