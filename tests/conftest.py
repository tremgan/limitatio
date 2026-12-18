"""Tests run off a 34 KB curated sample, never a dataset in the repo.

The sample keeps the trademarks the tests reason about, including the brand and
generic pairs that share a rule text and the Abilify block carrying a raw "<"
threshold, which is the tag-stripping regression. CI therefore needs no network
and never calls the federal API.

Set LIMITATIO_FULL_SNAPSHOT to a real sl-YYYY-MM.json.gz to run the same tests
over the whole corpus.
"""

import json
import os
import pathlib

import pytest

FIXTURE = pathlib.Path(__file__).parent / "fixtures" / "sl-sample.json.gz"
VOCAB = pathlib.Path(__file__).parent.parent / "vocab"


@pytest.fixture(scope="session", autouse=True)
def vocabulary(tmp_path_factory):
    """Point every lookup at the sample and the tracked vocabulary, never at a
    developer's `data/`.

    `data/` is gitignored, so an index built there exists on one machine and not
    in CI: two tests that asserted the vocabulary resolves Sunitinib passed
    locally and failed on the runner. It was also order-dependent, because
    `atc.default` is `lru_cache(maxsize=1)` and the `served` fixture moved
    LIMITATIO_DATA underneath it mid-session. Autouse, so no test can opt back
    into the ambient one by forgetting to ask.
    """
    from limitatio_compile import atc as build_atc
    from limitatio_compile import pull
    from limitatio_core import atc, vocab

    d = tmp_path_factory.mktemp("vocabulary")
    (d / "atc-drugs.json").write_text(
        json.dumps(build_atc.build(pull.load(FIXTURE)), ensure_ascii=False)
    )
    os.environ["LIMITATIO_DATA"] = str(d)
    os.environ["LIMITATIO_VOCAB"] = str(VOCAB)
    # Every cache that reads a vocabulary file. `_scales` and `_words` are the
    # two the severity path uses and they were missing, which is harmless only
    # while LIMITATIO_VOCAB points at the same directory the ambient default
    # resolves to.
    caches = (atc.default, vocab.specialties, vocab.grades, vocab._scales, vocab._words)
    for cache in caches:
        cache.cache_clear()
    yield d
    for cache in caches:
        cache.cache_clear()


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
    from limitatio_compile import main

    lims, stats = main.compile_all(blocks)
    return lims, stats


@pytest.fixture(scope="session")
def served(compiled, vocabulary):
    """Load the compiled predicates into Postgres, so the API tests exercise
    the real query path.

    Skipped when no disposable database is reachable: the store is four SQL
    statements, and a mocked store would only test the mock. CI runs a postgres
    service for this; locally, export LIMITATIO_TEST_DB_URL.

    This fixture DROPs the schema, and `limitatio_core` loads `.env` on import,
    so `LIMITATIO_DB_URL` is set even when the shell never set it. Pointed at
    the live database that combination makes `pytest` destroy production and
    reload it with the 52-block sample, which is what happened. So the URL has
    to be local, or named by the test-only variable -- naming it is the
    consent, and inheriting it is not.
    """
    import os
    from urllib.parse import urlsplit

    url = os.environ.get("LIMITATIO_TEST_DB_URL")
    if not url:
        url = os.environ.get("LIMITATIO_DB_URL")
        if not url:
            pytest.skip("no database; set LIMITATIO_TEST_DB_URL")
        if urlsplit(url).hostname not in ("localhost", "127.0.0.1", "::1"):
            pytest.skip(
                f"refusing to DROP SCHEMA on {urlsplit(url).hostname}: "
                "set LIMITATIO_TEST_DB_URL to a database you can lose"
            )

    import psycopg
    from limitatio import store
    from limitatio_compile.compiler import rules

    # The store reads LIMITATIO_DB_URL, not the test variable, so without this
    # the fixture loaded the sample into the disposable database and every
    # assertion then queried whatever `.env` points at. Against the live
    # database that reads as a passing suite measuring production: `/healthz`
    # answered 76 records from the deployed artifact while this fixture had just
    # written 52 somewhere else. Naming the test database has to redirect the
    # reader too, or it only redirects the writer.
    os.environ["LIMITATIO_DB_URL"] = url

    schema = pathlib.Path(__file__).resolve().parents[1] / "db" / "schema.sql"
    lims, _ = compiled
    with psycopg.connect(url) as conn:
        with conn.cursor() as cur:
            cur.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
            cur.execute(schema.read_text())
        conn.commit()
        load_module().load(lims, "2026-12", conn)

    # And name the run the fixture just loaded. `serving.toml` ships inside the
    # package and names the compiler of record -- the 70B over the annotated
    # blocks -- while this fixture compiles the sample with the rules, so the
    # shipped list matches nothing here and every query returns empty. That is
    # not a test artefact: it is the failure `test_serving` describes, where a
    # name that does not match the loaded run serves nothing and only a reload
    # fixes it. `LIMITATIO_COMPILER` is the override the store already has for
    # exactly this, and `runs()` is cached, so it has to be cleared.
    os.environ["LIMITATIO_COMPILER"] = rules.NAME
    store.runs.cache_clear()

    store._POOL = None
    yield store
    os.environ.pop("LIMITATIO_COMPILER", None)
    store.runs.cache_clear()
    if store._POOL is not None:
        store._POOL.close()
        store._POOL = None


def load_module():
    """db/ is a directory of scripts, so the loader is imported by path."""
    import importlib.util

    path = pathlib.Path(__file__).resolve().parents[1] / "db" / "load.py"
    spec = importlib.util.spec_from_file_location("limitatio_db_load", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod
