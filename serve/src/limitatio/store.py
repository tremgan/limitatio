"""Load compiled predicates. The serving side of the artifact seam.

Nothing here parses prose or imports a model. If the artifact is missing, that
is a deployment error, not something to fix by compiling at startup.
"""

import functools
import gzip
import json
import pathlib

from limitatio_core.paths import data_dir
from limitatio_core.schema import Limitatio
from pydantic import ValidationError


def latest_artifact(d: pathlib.Path | None = None) -> pathlib.Path:
    d = d or data_dir()
    files = sorted(d.glob("predicates-*.json.gz")) or sorted(d.glob("predicates-*.json"))
    if not files:
        raise FileNotFoundError(
            f"no compiled predicates in {d}; run `limitatio-build` from the compile package"
        )
    return files[-1]


def load(path: pathlib.Path | None = None) -> list[Limitatio]:
    """Every record the current contract can read, and a count of the rest.

    The artifact is compiled by another lifecycle: the monthly refresh writes it
    against whatever the schema was then, and the deploy ships whatever the
    refresh last exported. So a contract change can make a perfectly good blob
    partly unreadable -- tightening `prior_therapy` left 171 of 2,255 records
    carrying a kind that no longer exists. This was a bare list comprehension,
    so that was not 171 records skipped, it was a container that raised on the
    first one and never served a request.

    Dropping them is the lesser error and it is the project's own rule -- a
    rejection that crashes is worse than no rejection -- but a silent drop is
    not: a dropped block answers as though the drug carried no Limitatio. The
    count is on `/healthz` so a stale artifact is visible rather than merely
    survivable.
    """
    p = path or latest_artifact()
    opener = gzip.open if p.suffix == ".gz" else open
    with opener(p, "rt", encoding="utf-8") as f:
        rows = json.load(f)
    out, dropped = [], []
    for row in rows:
        try:
            out.append(Limitatio.model_validate(row))
        except ValidationError:
            dropped.append(row.get("trademark") or "?")
    _dropped.clear()
    _dropped.extend(dropped)
    return out


# Set by `load`, read by `/healthz`. A module-level list rather than a return
# value because every caller goes through the cached `by_trademark`.
_dropped: list[str] = []


def dropped() -> list[str]:
    """Trademarks whose records the current contract could not read."""
    return list(_dropped)


@functools.lru_cache(maxsize=1)
def _folded() -> dict[str, str]:
    """Lowercased trademark -> the spelling the Spezialitaetenliste uses.

    Callers type "cabometyx"; the list says "Cabometyx". A 404 on casing is the
    most likely way a request fails for a reason that is not about coverage.
    """
    return {k.lower(): k for k in by_trademark()}


def find(trademark: str) -> list | None:
    return by_trademark().get(_folded().get((trademark or "").strip().lower(), ""))


@functools.lru_cache(maxsize=1)
def by_trademark() -> dict[str, list[Limitatio]]:
    out: dict[str, list[Limitatio]] = {}
    for lim in load():
        out.setdefault(lim.trademark, []).append(lim)
    return out


def general(blocks: list[Limitatio]) -> Limitatio | None:
    """The "für alle vergütungspflichtigen Indikationen" header block, whose
    duties apply on top of whichever indication block matches."""
    return next((b for b in blocks if (b.indication_code or "").endswith(".XX")), None)
