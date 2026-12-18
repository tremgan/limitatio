"""Which runs answer is a committed decision, not an environment variable.

The snapshot advances with the data and needs no deploy. The compiler of
record does not: it is argued from a scoreboard, so it ships in the package
and travels with the release that was reviewed.

Needs no database. `runs()` and `_run_filter()` are the whole policy, and the
clause they build is checked as text rather than by querying.
"""

import pathlib

import pytest
from limitatio import store

#: The file the wheel carries. `store.SERVING` is resolved at import and so
#: already reflects a developer's own LIMITATIO_SERVING; the tests about the
#: shipped decision have to name the packaged path, not that global.
PACKAGED = pathlib.Path(store.__file__).parent / "serving.toml"


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    """`runs()` is cached, because a packaged file cannot change under a
    running process. Tests change it, so the cache is cleared around each."""
    monkeypatch.delenv("LIMITATIO_COMPILER", raising=False)
    monkeypatch.setattr(store, "SERVING", PACKAGED)
    store.runs.cache_clear()
    yield
    store.runs.cache_clear()


def _config(tmp_path, body):
    p = tmp_path / "serving.toml"
    p.write_text(body, encoding="utf-8")
    return p


def test_the_shipped_config_names_the_runs_that_answer():
    """The file in the package is the default, so an image with no
    environment set still serves a decided answer."""
    assert PACKAGED.exists(), "serving.toml must ship inside the package"
    assert store.runs(), "the shipped config names no run, so everything serves"


def test_the_shipped_config_names_the_run_the_artifact_carries():
    """`serving.toml` travels inside the wheel while the data travels through
    Postgres, so a name that does not match the loaded run serves nothing and a
    deploy cannot fix it -- only a reload can.

    It used to assert the opposite: that at least two runs were named, because
    `replay` gave a block to the model only when its spans verified and the
    rules answered the rest, and naming only the union lost 27 trademarks. The
    artifact stopped being mixed on 2026-12-18. One run compiles the 50
    annotated blocks and nothing else is loaded, so a second name would point at
    rows that are not there.
    """
    names = store.runs()
    assert names == ("llm:swiss-ai/apertus-v1.5-70b",), names
    assert not any(n in ("baseline", "rules") for n in names), (
        "the rules rows were dropped from the database, so naming them serves nothing")


def test_the_order_is_best_first(tmp_path, monkeypatch):
    """`setattr` and not `setenv`: LIMITATIO_SERVING is read once at import, so
    setting it here would do nothing and the test would read the shipped file."""
    monkeypatch.setattr(store, "SERVING", _config(tmp_path, """
[serve]
runs = ["union(x", "baseline"]
"""))
    store.runs.cache_clear()
    assert store.runs() == ("union(x", "baseline")


def test_runs_are_matched_as_a_prefix(tmp_path, monkeypatch):
    """A run name carries the model string, which the config should not have
    to repeat in full."""
    monkeypatch.setattr(store, "SERVING", _config(tmp_path, """
[serve]
runs = ["union(", "baseline"]
"""))
    store.runs.cache_clear()
    clause, args = store._run_filter()
    assert "^@ ANY(%s)" in clause, "a prefix operator, so `_` is not a wildcard"
    assert args == (["union(", "baseline"],)


def test_no_config_serves_every_run(tmp_path, monkeypatch):
    """A database holding one run needs no config, and a developer pointed at
    a scratch load should not have to write one."""
    monkeypatch.setattr(store, "SERVING", tmp_path / "absent.toml")
    store.runs.cache_clear()
    assert store.runs() == ()
    assert store._run_filter() == ("", ()), "an empty policy must not filter"


def test_the_environment_overrides_the_file(tmp_path, monkeypatch):
    """The override exists for an experiment. The decision still lives in the
    file, which is why the file is what ships."""
    monkeypatch.setattr(store, "SERVING", _config(tmp_path, """
[serve]
runs = ["baseline"]
"""))
    monkeypatch.setenv("LIMITATIO_COMPILER", "union")
    store.runs.cache_clear()
    assert store.runs() == ("union",)


def test_the_cache_cannot_be_mutated_by_a_caller():
    """One cached object is handed to every caller, and `info()` puts it in a
    response body. A tuple is what keeps a mutation downstream from changing
    what the process serves for the rest of its life."""
    assert isinstance(store.runs(), tuple)
    assert store.runs() is store.runs(), "the premise: the same object every time"
