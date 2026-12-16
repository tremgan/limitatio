"""Where snapshots and artifacts live.

Relative to the working directory, so an installed wheel behaves the same as a
checkout. Shared because the compiler writes what the serving tier reads, and
the two must agree on the name without importing each other.
"""

import os
import pathlib


def data_dir() -> pathlib.Path:
    return pathlib.Path(os.environ.get("LIMITATIO_DATA") or "data")


def artifact_path(month: str) -> pathlib.Path:
    return data_dir() / f"predicates-{month}.json.gz"
