"""Snapshot to compiled predicates. This is the seam between the two packages.

The serving package never imports anything here. It reads the artifact this
writes, so compiling can run on a cluster with a GPU while serving runs on a
clinic workstation with neither.
"""

import argparse
import pathlib
import statistics

from limitatio_core.evaluate import contradictions
from limitatio_core.paths import artifact_path
from limitatio_core.schema import Limitatio

from . import artifact, pull, spans
from .compiler import guards, llm, replay, rules
from .segment import MARKUP


def compile_all(blocks: list[dict], compiler=rules.compile_block) -> tuple[list[Limitatio], dict]:
    """Compile every block, rejecting any predicate with an unverifiable span.

    One record per (trademark, indication code, text), which is the grain
    serving needs: 52 rule texts are shared verbatim between a brand and its
    generics with no indication code to separate them, so deduplicating on the
    text alone loses the generic entirely.

    Distinct texts are compiled once and reused, since that is the unit of work
    and the expensive one when a model is doing it.

    A rejected compile is dropped and counted, never repaired. A span that is
    not in the source means the compiler invented a condition; a quoted number
    that is absent from its own span means it invented the value instead.
    """
    kept: list[Limitatio] = []
    rejected: list[dict] = []
    refuses: list[dict] = []
    seen: set[tuple[str, str | None, str]] = set()
    by_text: dict[str, Limitatio | None] = {}
    cov: list[float] = []

    for b in blocks:
        code = b.get("indication_code") or None
        text = MARKUP.plain(b.get("description") or "")
        if not text:
            continue
        key = (b.get("trademark") or "", code, text)
        if key in seen:
            continue
        seen.add(key)

        if text not in by_text:
            lim = compiler(b)
            bad = (
                spans.verify(lim.entry, lim.text)
                + spans.unsupported(lim.entry)
                + spans.vacuous(lim.entry)
                if lim.entry
                else []
            )
            if bad:
                by_text[text] = None
                rejected.append(
                    {"trademark": lim.trademark, "code": lim.indication_code, "spans": bad}
                )
            elif lim.entry and (why := contradictions(lim.entry)):
                # A predicate no patient can satisfy is a confident wrong answer
                # in the refusing direction, and it looks exactly like a strict
                # block from the outside. Serving `unknown` instead is the same
                # rule the scorer and `api.py` already apply to an empty
                # predicate: a compiler that cannot be satisfied knows nothing.
                #
                # Reached by the real corpus, not hypothetically. Qarziba says
                # "in Kombination mit Isotretinoin oder als Monotherapie" and
                # the model reads both correctly; the flat `AllOf` then demands
                # a patient who is simultaneously combined and alone. Until a
                # route pass can emit the `AnyOf` the prose states, the honest
                # answer is that this block has no compiled predicate.
                # The compiler keeps its name. Blanking it would be read by
                # `load.py` as "the rules", which is what blank means for an
                # artifact written before that field existed, and the record
                # would then load under a run `serving.toml` does not name and
                # vanish from the site altogether -- 30 of 72 records here. The
                # run did compile this block; `with_condition` is what says the
                # predicate did not survive.
                by_text[text] = lim.model_copy(update={"entry": None})
                refuses.append(
                    {"trademark": lim.trademark, "indication_code": lim.indication_code,
                     "why": why}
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

    by_compiler: dict[str, int] = {}
    for x in kept:
        by_compiler[x.compiler or "none"] = by_compiler.get(x.compiler or "none", 0) + 1
    withent = [x for x in kept if x.entry and x.entry.of]
    # Must be empty: an unsatisfiable predicate loses its entry above. Kept as a
    # cross-check rather than deleted, because the drop and the report are in
    # different places and a future compiler could reach one without the other.
    still_unsat = [x.trademark for x in withent if contradictions(x.entry)]
    cov = cov or [0.0]
    stats = {
        "blocks_in": len(blocks),
        "records": len(kept),
        "distinct_texts": len(by_text),
        "rejected": len(rejected),
        "rejected_detail": rejected[:20],
        # What the vocabulary filters removed, beside what the span check
        # rejected. A tightened value space used to leave no trace here at all,
        # so it read as free: the span rejection was the only visible cost of a
        # compile dropping something.
        "guard_drops": guards.drops(),
        # Predicates no patient can satisfy. A block that refuses every request
        # looks exactly like a strict one, so this was invisible until someone
        # queried the artifact by hand.
        # Counted even though the entry is dropped: the rate is a quality
        # signal about the compiler and suppressing it would hide exactly the
        # defect that made the drop necessary.
        "unsatisfiable": len(refuses),
        "unsatisfiable_detail": refuses[:20],
        "served_unsatisfiable": len(still_unsat),
        "with_condition": len(withent),
        # A mixed artifact is the normal case now: a measured model run over the
        # blocks it was scored on, the rules everywhere else. Reporting the
        # split is what stops "compiled by Apertus" being said of all 2,255.
        "by_compiler": by_compiler,
        # Predictions whose spans did not verify, answered by the rules instead
        # of dropping the block. A quality signal for the run.
        "replay_fell_back": len(replay.FELL_BACK),
        # Predictions carrying a node this schema no longer accepts, which is
        # what a tightening does to a file written before it. Reported, because
        # `_entry` names the block precisely so the loss is not absorbed, and
        # until now nothing read the list it names them into.
        "replay_dropped": len(replay.DROPPED),
        "coverage_mean": round(statistics.mean(cov), 4),
        "coverage_median": round(statistics.median(cov), 4),
    }
    return kept, stats


def condition_text(html: str) -> str:
    """The text coverage is measured against: the whole block.

    It used to be the condition-routed segments, because the only compiler was
    routed and counting the price-model and cross-reference prose it never read
    understated it roughly fourfold. Nothing is routed now, so a filtered
    denominator would be measuring the compiler against a text chosen by a cue
    list. Coverage is therefore lower than the figure recorded before
    2026-12-17 and not comparable with it.
    """
    return MARKUP.plain(html)


COMPILERS = {"rules": rules, "llm": llm, "replay": replay}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--snapshot", type=pathlib.Path, default=None)
    ap.add_argument("--out", type=pathlib.Path, default=None)
    ap.add_argument("--compiler", choices=tuple(COMPILERS), default="rules")
    ap.add_argument(
        "--gold",
        type=pathlib.Path,
        default=None,
        help="restrict to the blocks named in a gold file, by text_hash",
    )
    ap.add_argument(
        "--trademark",
        action="append",
        default=None,
        help="keep this preparation too, beside --gold. Repeatable.",
    )
    ap.add_argument(
        "--predictions",
        type=pathlib.Path,
        default=None,
        help="a scored predictions file to replay; implies --compiler replay",
    )
    a = ap.parse_args()
    if a.predictions:
        a.compiler = "replay"
    elif a.compiler == "replay":
        ap.error("--compiler replay needs --predictions")
    mod = COMPILERS[a.compiler]
    if a.predictions:
        print(f"  replaying {replay.use(a.predictions)}")

    snap = a.snapshot or pull.latest(pull.data_dir())
    month = snap.name.removeprefix("sl-").removesuffix(".json.gz")
    blocks = pull.blocks(pull.load(snap))
    if a.gold or a.trademark:
        # The annotated 50, selected by text_hash so the generics sharing a
        # rule text come too, which is the grain the gold set was drawn on.
        # Named preparations are unioned on top, so a drug the demo talks about
        # can be included without an annotation.
        import json as _json

        from .artifact import text_hash

        want = {r["text_hash"] for r in _json.loads(a.gold.read_text())} if a.gold else set()
        names = {t.lower() for t in (a.trademark or [])}
        blocks = [
            b for b in blocks
            if text_hash(MARKUP.plain(b.get("description") or "")) in want
            or (b.get("trademark") or "").lower() in names
        ]
        print(f"  filter: {len(want)} gold texts + {len(names)} named -> {len(blocks)} blocks")
    lims, stats = compile_all(blocks, compiler=mod.compile_block)

    out = a.out or artifact_path(month)
    artifact.export(lims, out)
    print(f"{snap.name} -> {out.name}")
    for k, v in stats.items():
        if k != "rejected_detail":
            print(f"  {k:18} {v}")


if __name__ == "__main__":
    main()
