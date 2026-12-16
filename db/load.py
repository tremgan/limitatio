"""Load compiled predicates into Postgres. The writing half of the database.

Runs offline beside the compiler. The serving tier only reads, and nothing here
is imported by `limitatio.*`: the two halves meet in the database.

`payload` carries the exact Limitatio and is the only source of truth. The
`predicate` tree and the nine `pred_*` tables project it into columns, so a
question about the vocabulary is a query.
"""

import argparse
import gzip
import hashlib
import json
import os
import pathlib
import re

import psycopg
from limitatio_core.schema import Limitatio
from psycopg.types.json import Json

#: A publication month, and the only shape `snapshot.month` may take.
#:
#: `store.CURRENT` picks what the site serves with `ORDER BY month DESC` over
#: TEXT, so the lexical order is the chronological order only while every month
#: has this shape. One that does not sorts above every real month and silently
#: becomes current: an artifact named `pred-check.json.gz` loaded as the month
#: `pred-check`, which outranks `2026-12` on the first character, and the live
#: site served 52 sample blocks until the row was deleted.
#:
#: The month is derived from a filename, so it is caller input and belongs here
#: rather than only in whatever script happens to call `load`.
MONTH = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")

#: kind -> (table, the columns that kind carries beyond the base row)
KIND_TABLE = {
    "diagnosis": ("pred_diagnosis", ("any_of",)),
    "age": ("pred_age", ("min_years", "max_years")),
    "severity": ("pred_severity", ("level",)),
    "prior_therapy": ("pred_prior_therapy", ("negated", "any_of", "min_count",
                                             "max_count", "outcome")),
    "combination_partner": ("pred_combination_partner", ("partner",)),
    "prescriber_specialty": ("pred_prescriber_specialty", ("any_of", "institution")),
    "risk_profile": ("pred_risk_profile", ("any_of",)),
    "dose_ceiling": ("pred_dose_ceiling", ("mg", "per", "per_n")),
    "lab_value": ("pred_lab_value", ("analyte", "op", "value", "unit")),
}


def dsn() -> str:
    url = os.environ.get("LIMITATIO_DB_URL")
    if not url:
        raise SystemExit("set LIMITATIO_DB_URL (see .env.example)")
    return url


def _node(cur, limitatio_id: int, node, parent: int | None, ord_: int) -> int:
    """Insert one node, then its children. Depth-first, so `ord` is stable."""
    group = node.kind in ("all_of", "any_of")
    cur.execute(
        "INSERT INTO predicate (limitatio_id, parent_id, ord, kind, span, negated)"
        " VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
        (limitatio_id, parent, ord_, node.kind,
         None if group else node.span,
         None if group else node.negated),
    )
    pid = cur.fetchone()[0]
    if group:
        return 1 + sum(_node(cur, limitatio_id, c, pid, i) for i, c in enumerate(node.of))
    table, cols = KIND_TABLE[node.kind]
    vals = [getattr(node, c) for c in cols]
    cur.execute(
        f"INSERT INTO {table} (predicate_id, {', '.join(cols)})"
        f" VALUES (%s{', %s' * len(cols)})",
        (pid, *vals),
    )
    return 1


def _run_id(cur, run: dict) -> int:
    """Upsert the run and return its id, refreshing what the caller supplied.

    `DO UPDATE` over the real columns, not the no-op `SET name = EXCLUDED.name`
    it replaces. That no-op existed only because `DO NOTHING` returns no row for
    `RETURNING`, and its effect was to pin every provenance column to whichever
    load first used the name: a prompt edit that kept the run name left the
    database asserting the old `prompt_sha256` for good. Only the columns the
    caller actually passed are overwritten, so re-loading a month without
    `--run-meta` does not blank what a previous load recorded.
    """
    cols = [k for k in ("name", "model", "endpoint", "backend", "temperature",
                        "seed", "max_tokens", "prompt_sha256", "gold_sha256")
            if run.get(k) is not None]
    fresh = ", ".join(f"{c} = EXCLUDED.{c}" for c in cols if c != "name")
    cur.execute(
        f"INSERT INTO compiler_run ({', '.join(cols)})"
        f" VALUES ({', '.join(['%s'] * len(cols))})"
        f" ON CONFLICT (name) DO UPDATE SET run_at = now()"
        f"{', ' + fresh if fresh else ''} RETURNING id",
        tuple(run[c] for c in cols),
    )
    return cur.fetchone()[0]


def load(records: list[Limitatio], month: str, conn, meta: dict | None = None) -> dict:
    """Replace each (snapshot, run) this artifact touches, wholesale.

    Each record names its own run. A replayed artifact is deliberately mixed:
    blocks a model run was scored on carry its name and the remainder carry the
    rules, so one name for the file would overstate what the model produced.
    """
    if not MONTH.match(month or ""):
        raise ValueError(f"snapshot month must be YYYY-MM, not {month!r}")
    meta = meta or {}
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO snapshot (month, n_blocks) VALUES (%s, %s)"
            " ON CONFLICT (month) DO UPDATE SET n_blocks = EXCLUDED.n_blocks"
            " RETURNING id",
            (month, len(records)),
        )
        snap = cur.fetchone()[0]

        runs = {}
        for name in sorted({x.compiler or "baseline" for x in records}):
            runs[name] = _run_id(cur, {"name": name, **meta.get(name, {})})
            # ON DELETE CASCADE carries the tree and the kind rows with it
            cur.execute("DELETE FROM limitatio WHERE snapshot_id = %s AND run_id = %s",
                        (snap, runs[name]))

        nodes = 0
        for x in records:
            cur.execute(
                "INSERT INTO limitatio (snapshot_id, run_id, trademark, indication_code,"
                " text_hash, text, valid_from, valid_to, requires_cost_approval,"
                " transmit_code, payload)"
                " VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id",
                (snap, runs[x.compiler or "baseline"], x.trademark, x.indication_code or "",
                 hashlib.sha256(x.text.encode()).hexdigest()[:16], x.text,
                 x.valid_from, x.valid_to, x.requires_cost_approval,
                 x.transmit_code, Json(x.model_dump(mode="json"))),
            )
            lid = cur.fetchone()[0]
            if x.entry:
                nodes += _node(cur, lid, x.entry, None, 0)
    conn.commit()
    by_run = {}
    for x in records:
        k = x.compiler or "baseline"
        by_run[k] = by_run.get(k, 0) + 1
    return {"snapshot": month, "records": len(records),
            "predicate_nodes": nodes, "by_run": by_run}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("artifact", type=pathlib.Path, help="data/predicates-YYYY-MM.json.gz")
    ap.add_argument(
        "--month",
        default=None,
        help="the publication month; default: from the filename. A filtered "
             "artifact still belongs to its month, so pass it when the name "
             "carries the selection.",
    )
    ap.add_argument(
        "--run-meta",
        type=pathlib.Path,
        default=None,
        help="a predictions file whose `meta` records how a model run was "
             "configured: model, endpoint, backend, temperature, seed, "
             "max_tokens, prompt_sha256, gold_sha256. Without it those columns "
             "stay NULL, which is correct for the rules and a hole for a model "
             "run, since the README's caveat is about exactly this.",
    )
    a = ap.parse_args()

    with gzip.open(a.artifact, "rt", encoding="utf-8") as f:
        rows = json.load(f)
    records = [Limitatio.model_validate(r) for r in rows]
    month = a.month or a.artifact.name.removeprefix("predicates-").removesuffix(".json.gz")
    # Before connecting, so a mistyped --out fails at the terminal rather than
    # inside a transaction against whatever LIMITATIO_DB_URL points at.
    if not MONTH.match(month):
        raise SystemExit(
            f"'{month}' is not a publication month. The snapshot is named from the "
            "filename, so pass --month YYYY-MM for an artifact named anything else."
        )

    # Keyed by run name, which is what `load` groups records by, so a mixed
    # artifact gives each half its own provenance and the rules keep theirs
    # empty. Read before connecting, like the month check above.
    meta = {}
    if a.run_meta:
        m = json.loads(a.run_meta.read_text())["meta"]
        meta[m["name"]] = {k: v for k, v in m.items() if k != "name"}

    with psycopg.connect(dsn()) as conn:
        stats = load(records, month, conn, meta)
    for k, v in stats.items():
        print(f"  {k:18} {v}")


if __name__ == "__main__":
    main()
