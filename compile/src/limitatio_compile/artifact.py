"""The export that crosses the seam, and the key it is addressed by.

`compile/` and `backend/` never import each other; they meet in Postgres. This
writes the file in between: `db/load.py` reads it, validates every record back
through `Limitatio` and projects it into the tables the API selects from. So
the artifact is a handover format, not a store -- nothing queries it, and it
is rewritten whole each month.
"""

import gzip
import hashlib
import json
import pathlib

from limitatio_core.schema import Limitatio


def text_hash(text: str) -> str:
    """The compile cache key, and what a predictions file is indexed by.

    Content-addressed rather than keyed on the trademark, because 2,255 records
    carry only 1,600 distinct texts: the same Limitatio prose is reused across
    pack sizes, so compiling by drug would pay for the same block many times.
    """
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def export(lims: list[Limitatio], path: pathlib.Path) -> pathlib.Path:
    """Gzipped JSON, one object per record, loaded by `db/load.py`."""
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps([x.model_dump() for x in lims], ensure_ascii=False, separators=(",", ":"))
    with gzip.open(path, "wt", encoding="utf-8") as f:
        f.write(payload)
    return path
