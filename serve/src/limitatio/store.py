"""Read compiled predicates from Postgres. The serving side of the seam.

Nothing here parses prose or imports a model. The database is written offline
by `db/load.py` and the API only selects.

Queries run per request against an indexed column. That costs a few
milliseconds and makes a new monthly snapshot visible the moment it lands,
with no redeploy and no cache to invalidate.
"""

import functools
import os
import pathlib
import tomllib

from limitatio_core.schema import Limitatio
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

#: Which runs may answer, best first. Shipped inside the package, so the choice
#: travels with the release that was reviewed rather than with the environment
#: that started the container. LIMITATIO_SERVING points at another file, which
#: is how a test or a one-off serves a different run.
#:
#: `or`, not a `get` default: `.env.example` ships the key blank, python-dotenv
#: puts that empty string in the environment, and `Path("")` is the working
#: directory -- which exists, so the guard in `runs()` passes and `read_text`
#: then fails on a directory. Every route 500s, `/healthz` included.
SERVING = pathlib.Path(
    os.environ.get("LIMITATIO_SERVING") or pathlib.Path(__file__).parent / "serving.toml"
)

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

@functools.cache
def runs() -> tuple[str, ...]:
    """The run names that may answer, best first, from `serving.toml`.

    Cached, because it is read per query and a file the image ships cannot
    change under a running process. A tuple, because the cache hands every
    caller the same object and `info()` puts it in a response body.

    Empty serves every run, which only a LIMITATIO_SERVING pointed somewhere
    else can reach: the packaged file always exists and always names two runs,
    so a shipped image has a decided answer and the permissive path is for a
    scratch load, not a default. A configured run that matches nothing in the
    database therefore serves zero rows -- see `info()`, which reports what it
    was told to serve beside what it found.

    LIMITATIO_COMPILER still wins when it is set. It names one prefix, and it
    is the override for an experiment, not the place the decision lives.
    """
    env = os.environ.get("LIMITATIO_COMPILER", "").strip()
    if env:
        return (env,)
    if not SERVING.exists():
        return ()
    doc = tomllib.loads(SERVING.read_text(encoding="utf-8"))
    return tuple(str(r) for r in doc.get("serve", {}).get("runs", []) if str(r).strip())


def _run_filter() -> tuple[str, tuple]:
    """The clause and its arguments, kept together so the two cannot drift.

    A prefix match, so a run name carrying a model string need not be repeated
    in full. `^@` and not LIKE, because the names are built from model strings
    and an `_` in one would be a wildcard that quietly widened the match.

    The configured runs partition the snapshot today, so this filters and does
    not rank: two runs that both compiled one text would both answer, and
    `serving.toml` records what to do about that if it ever happens.
    """
    want = runs()
    if not want:
        return "", ()
    return (
        " AND l.run_id IN (SELECT id FROM compiler_run WHERE name ^@ ANY(%s))",
        (list(want),),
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
        # What this process was told to serve, beside what it actually found.
        # Empty means every run. The interesting case is a configured run with
        # no records against it: the month loaded without the compiler of
        # record, and the counts above are its fallback answering alone.
        "serving": runs(),
    }


def general(blocks: list[Limitatio]) -> Limitatio | None:
    """The "für alle vergütungspflichtigen Indikationen" header block, whose
    duties apply on top of whichever indication block matches."""
    return next((b for b in blocks if (b.indication_code or "").endswith(".XX")), None)
