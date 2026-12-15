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
    from limitatio_compile import build

    lims, stats = build.compile_all(blocks)
    return lims, stats


@pytest.fixture(scope="session")
def served(compiled, vocabulary):
    """Export the compiled predicates beside the test vocabulary.

    The same directory on purpose: LIMITATIO_DATA carries both the artifact and
    the drug index, so giving the artifact its own would take the vocabulary
    away from every test that ran after this fixture.
    """
    from limitatio import store
    from limitatio_compile import lake

    lims, _ = compiled
    lake.export(lims, vocabulary / "predicates-test.json.gz")
    store.by_trademark.cache_clear()
    yield store
    store.by_trademark.cache_clear()
