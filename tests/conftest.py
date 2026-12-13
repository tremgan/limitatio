"""Tests run off a 34 KB curated sample, never a dataset in the repo.

The sample keeps the trademarks the tests reason about, including the brand and
generic pairs that share a rule text and the Abilify block carrying a raw "<"
threshold, which is the tag-stripping regression. CI therefore needs no network
and never calls the federal API.

Set LIMITATIO_FULL_SNAPSHOT to a real sl-YYYY-MM.json.gz to run the same tests
over the whole corpus.
"""

import os
import pathlib

import pytest

FIXTURE = pathlib.Path(__file__).parent / "fixtures" / "sl-sample.json.gz"


@pytest.fixture(scope="session")
def snapshot() -> pathlib.Path:
    full = os.environ.get("LIMITATIO_FULL_SNAPSHOT")
    return pathlib.Path(full) if full else FIXTURE


@pytest.fixture(scope="session")
def is_full(snapshot) -> bool:
    return snapshot != FIXTURE


@pytest.fixture(scope="session")
def blocks(snapshot):
    from limitatio_compile import pull

    return pull.blocks(pull.load(snapshot))


@pytest.fixture(scope="session")
def compiled(blocks):
    from limitatio_compile import build

    lims, stats = build.compile_all(blocks)
    return lims, stats


@pytest.fixture(scope="session")
def served(compiled, tmp_path_factory):
    """Export the compiled predicates and point the serving store at them."""
    from limitatio import store
    from limitatio_compile import lake

    lims, _ = compiled
    d = tmp_path_factory.mktemp("artifact")
    lake.export(lims, d / "predicates-test.json.gz")
    os.environ["LIMITATIO_DATA"] = str(d)
    store.by_trademark.cache_clear()
    yield store
    store.by_trademark.cache_clear()
    os.environ.pop("LIMITATIO_DATA", None)
