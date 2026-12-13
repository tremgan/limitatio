"""The contract both halves share: the predicate schema, how a predicate is
evaluated against a case, and where the artifact lives.

Importing this also loads `.env`, because the compilers read their settings at
import time and both halves depend on this package, so it is the one place
that runs before anything needs a variable.
"""

import os
import pathlib


def load_dotenv(path: str | os.PathLike = ".env") -> list[str]:
    """Read KEY=value lines into the environment, returning the names set.

    `setdefault`, never overwrite: a variable already in the environment was
    put there deliberately -- by a SLURM script, a container, or a one-off on
    the command line -- and a file on disk should not win against it.

    Deliberately not python-dotenv. Eight lines against a dependency in the
    package that the serving image is built from, which is the one place worth
    being strict about.
    """
    f = pathlib.Path(path)
    if not f.is_file():
        return []
    done = []
    for line in f.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, _, v = line.partition("=")
        k, v = k.strip().removeprefix("export "), v.strip().strip("\"'")
        if k:
            os.environ.setdefault(k, v)
            done.append(k)
    return done


load_dotenv()
