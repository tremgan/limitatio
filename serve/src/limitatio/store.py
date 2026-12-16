"""Read compiled predicates from Postgres. The serving side of the seam.

Nothing here parses prose or imports a model. The database is written offline
by `db/load.py` and the API only selects.

Queries run per request against an indexed column. That costs a few
milliseconds and makes a new monthly snapshot visible the moment it lands,
with no redeploy and no cache to invalidate.
"""

import os

from limitatio_core.schema import Limitatio
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

#: Routes are sync, so FastAPI runs them in a threadpool and the connection is
#: shared across threads. Built lazily to keep import side-effect free.
_POOL: ConnectionPool | None = None


def pool() -> ConnectionPool:
    global _POOL
    if _POOL is None:
        url = os.environ.get("LIMITATIO_DB_URL")
        if not url:
            raise RuntimeError("LIMITATIO_DB_URL is not set; see .env.example")
        _POOL = ConnectionPool(
            url, min_size=1, max_size=4, open=True, kwargs={"row_factory": dict_row}
        )
    return _POOL


def _rows(sql: str, args: tuple = ()) -> list[dict]:
    with pool().connection() as conn, conn.cursor() as cur:
        cur.execute(sql, args)
        return cur.fetchall()


#: The newest snapshot, as a subselect evaluated per query, so a load lands
#: without restarting the process.
CURRENT = "(SELECT id FROM snapshot ORDER BY month DESC LIMIT 1)"

#: Which compiler serves. The database holds several runs of the same snapshot
#: so they can be compared, and a query over the snapshot alone would return
#: one block once per run. LIMITATIO_COMPILER names the run of record; it
#: matches a prefix, so `union` selects the Apertus union without repeating the
#: model string. Unset serves every run, which is correct only while the runs
#: are disjoint.
def _run_filter() -> tuple[str, tuple]:
    """The clause and its argument, kept together so the two cannot drift."""
    want = os.environ.get("LIMITATIO_COMPILER", "").strip()
    if not want:
        return "", ()
    return (
        " AND l.run_id IN (SELECT id FROM compiler_run WHERE name LIKE %s)",
        (want + "%",),
    )


def find(trademark: str) -> list[Limitatio] | None:
    """Every block of one preparation, or None if the list does not carry it.

    Matched case-insensitively against the indexed `lower(trademark)`: callers
    type "cabometyx" and the Spezialitätenliste says "Cabometyx", which is the
    likeliest way a request fails for a reason unrelated to coverage.
    """
    clause, args = _run_filter()
    rows = _rows(
        "SELECT l.payload FROM limitatio l"
        f" WHERE l.snapshot_id = {CURRENT} AND lower(l.trademark) = lower(%s)"
        f"{clause} ORDER BY l.indication_code",
        ((trademark or "").strip(), *args),
    )
    return [Limitatio.model_validate(r["payload"]) for r in rows] or None


def every() -> list[Limitatio]:
    """Every block of the current snapshot, for the linear Art. 71a scan."""
    clause, args = _run_filter()
    rows = _rows(
        "SELECT l.payload FROM limitatio l"
        f" WHERE l.snapshot_id = {CURRENT}{clause}"
        " ORDER BY l.trademark, l.indication_code",
        args,
    )
    return [Limitatio.model_validate(r["payload"]) for r in rows]


def trademarks(q: str = "", limit: int = 50) -> tuple[int, list[str]]:
    """Distinct preparation names, filtered server-side so a search box costs
    one indexed query."""
    like = f"%{(q or '').strip().lower()}%"
    clause, args = _run_filter()
    n = _rows(
        "SELECT count(DISTINCT l.trademark) AS n FROM limitatio l"
        f" WHERE l.snapshot_id = {CURRENT} AND lower(l.trademark) LIKE %s"
        f"{clause}", (like, *args)
    )[0]["n"]
    rows = _rows(
        "SELECT DISTINCT l.trademark FROM limitatio l"
        f" WHERE l.snapshot_id = {CURRENT} AND lower(l.trademark) LIKE %s"
        f"{clause} ORDER BY l.trademark LIMIT %s", (like, *args, limit)
    )
    return n, [r["trademark"] for r in rows]


def info() -> dict:
    """What the service is serving: which publication, which compiler produced
    each record, and how many of each."""
    clause, args = _run_filter()
    rows = _rows(
        "SELECT s.month, r.name AS compiler, count(*) AS records"
        " FROM limitatio l"
        " JOIN snapshot s ON s.id = l.snapshot_id"
        " JOIN compiler_run r ON r.id = l.run_id"
        f" WHERE l.snapshot_id = {CURRENT}{clause}"
        " GROUP BY 1, 2 ORDER BY 3 DESC", args
    )
    # Counted over the snapshot, since a preparation can be compiled by one run
    # and fall back to another: summing or maxing the per-compiler counts gives
    # the wrong total either way.
    totals = _rows(
        "SELECT count(*) AS blocks, count(DISTINCT l.trademark) AS trademarks"
        f" FROM limitatio l WHERE l.snapshot_id = {CURRENT}{clause}", args
    )[0]
    return {
        "snapshot": rows[0]["month"] if rows else None,
        "blocks": totals["blocks"],
        "trademarks": totals["trademarks"],
        "compilers": {r["compiler"]: r["records"] for r in rows},
    }


def general(blocks: list[Limitatio]) -> Limitatio | None:
    """The "für alle vergütungspflichtigen Indikationen" header block, whose
    duties apply on top of whichever indication block matches."""
    return next((b for b in blocks if (b.indication_code or "").endswith(".XX")), None)
