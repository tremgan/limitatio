"""Load compiled predicates. The serving side of the artifact seam.

Nothing here parses prose or imports a model. If the artifact is missing, that
is a deployment error, not something to fix by compiling at startup.
"""

import functools
import gzip
import json
import os
import pathlib

from .schema import Limitatio


def data_dir() -> pathlib.Path:
    """Relative to the working directory, so an installed wheel behaves the
    same as a checkout."""
    return pathlib.Path(os.environ.get("PROVISO_DATA", "data"))


def artifact_path(month: str) -> pathlib.Path:
    return data_dir() / f"predicates-{month}.json.gz"


def latest_artifact(d: pathlib.Path | None = None) -> pathlib.Path:
    d = d or data_dir()
    files = sorted(d.glob("predicates-*.json.gz")) or sorted(d.glob("predicates-*.json"))
    if not files:
        raise FileNotFoundError(
            f"no compiled predicates in {d}; run `proviso-build` from the compile package"
        )
    return files[-1]


def load(path: pathlib.Path | None = None) -> list[Limitatio]:
    p = path or latest_artifact()
    opener = gzip.open if p.suffix == ".gz" else open
    with opener(p, "rt", encoding="utf-8") as f:
        return [Limitatio.model_validate(x) for x in json.load(f)]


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
