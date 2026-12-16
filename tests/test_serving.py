"""Which runs answer is a committed decision, not an environment variable.

The snapshot advances with the data and needs no deploy. The compiler of
record does not: it is argued from a scoreboard, so it ships in the package
and travels with the release that was reviewed.

Needs no database. `runs()` and `_run_filter()` are the whole policy, and the
clause they build is checked as text rather than by querying.
"""

import pytest
from limitatio import store


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    """`runs()` is cached, because a packaged file cannot change under a
    running process. Tests change it, so the cache is cleared around each."""
    monkeypatch.delenv("LIMITATIO_COMPILER", raising=False)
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
    assert store.SERVING.exists(), "serving.toml must ship inside the package"
    assert store.runs(), "the shipped config names no run, so everything serves"


def test_a_replayed_artifact_needs_its_fallback_named():
    """`replay` gives a block to the model run only when its spans verify and
    the rules answer the rest, so one run name serves neither half. On the
    2026-12 snapshot, naming only the union loses 27 trademarks."""
    assert len(store.runs()) >= 2, "a mixed artifact needs the fallback listed too"
    assert store.runs()[-1] == "baseline", "the rules are the last resort, so last"


def test_the_order_is_best_first(tmp_path, monkeypatch):
    monkeypatch.setenv("LIMITATIO_SERVING", str(_config(tmp_path, """
[serve]
runs = ["union(x", "baseline"]
""")))
    monkeypatch.setattr(store, "SERVING", tmp_path / "serving.toml")
    store.runs.cache_clear()
    assert store.runs() == ["union(x", "baseline"]


def test_runs_are_matched_as_a_prefix(tmp_path, monkeypatch):
    """A run name carries the model string, which the config should not have
    to repeat in full."""
    monkeypatch.setattr(store, "SERVING", _config(tmp_path, """
[serve]
runs = ["union(", "baseline"]
"""))
    store.runs.cache_clear()
    clause, args = store._run_filter()
    assert "LIKE ANY(%s)" in clause
    assert args == (["union(%", "baseline%"],)


def test_no_config_serves_every_run(tmp_path, monkeypatch):
    """A database holding one run needs no config, and a developer pointed at
    a scratch load should not have to write one."""
    monkeypatch.setattr(store, "SERVING", tmp_path / "absent.toml")
    store.runs.cache_clear()
    assert store.runs() == []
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
    assert store.runs() == ["union"]
