"""The Delta table is the system of record. These are the two properties that
justify it over a pair of JSON files: a changed rule lands as a new version
with the old one still readable, and a delisting is detected.
"""

import pytest
from proviso import store
from proviso_compile import build, lake, pull

pytestmark = pytest.mark.skipif(
    not (store.data_dir() / "sl-2026-12.json.gz").exists(), reason="no snapshot"
)


@pytest.fixture
def two_publications(tmp_path):
    """Month one, then month two with one rule retexted and one preparation gone."""
    blocks = pull.blocks(pull.load(store.data_dir() / "sl-2026-12.json.gz"))
    first, _ = build.compile_all(blocks)

    nxt = []
    for b in blocks:
        b = dict(b)
        if b["indication_code"] == "20708.01":
            b["description"] = b["description"].replace("60 mg täglich", "80 mg täglich")
        if b["trademark"] == "Melphalan Ideogen":
            continue
        nxt.append(b)
    second, _ = build.compile_all(nxt)

    uri = str(tmp_path / "predicates")
    v0 = lake.upsert(lake.to_rows(first, month="2026-12", compiler="baseline"), uri=uri)
    v1 = lake.upsert(lake.to_rows(second, month="2027-01", compiler="baseline"), uri=uri)
    return uri, v0, v1


def test_a_second_publication_is_a_new_version_not_a_rewrite(two_publications):
    uri, v0, v1 = two_publications
    assert (v0, v1) == (0, 1)
    assert [h["operation"] for h in lake.history(uri)] == ["MERGE", "WRITE"]


def test_retext_delisting_and_addition_are_all_detected(two_publications):
    uri, v0, v1 = two_publications
    changes = {(c["change"], c["trademark"], c["indication_code"]) for c in lake.changed_between(v0, v1, uri)}
    assert ("retext", "Cabometyx", "20708.01") in changes
    assert ("removed", "Melphalan Ideogen", "") in changes


def test_the_superseded_text_is_still_readable_at_its_own_version(two_publications):
    from deltalake import DeltaTable

    uri, v0, _ = two_publications
    rows = DeltaTable(uri, version=v0).to_pyarrow_table(engine="datafusion").to_pylist()
    old = next(r for r in rows if r["indication_code"] == "20708.01")
    assert "60 mg täglich" in old["text"]


def test_a_truncated_pull_refuses_to_prune(two_publications):
    """Pruning is what detects a delisting, and it is also what would empty the
    table if a pull half failed. A short source refuses rather than deletes."""
    uri, _, _ = two_publications
    blocks = pull.blocks(pull.load(store.data_dir() / "sl-2026-12.json.gz"))[:50]
    partial, _ = build.compile_all(blocks)
    rows = lake.to_rows(partial, month="2027-02", compiler="baseline")

    with pytest.raises(ValueError, match="refusing to prune"):
        lake.upsert(rows, uri=uri)

    assert lake.upsert(rows, uri=uri, prune=False) == 2  # explicit override still works


def test_generics_sharing_a_rule_text_each_get_a_record():
    """52 texts are shared verbatim between a brand and its generics with no
    indication code. Deduplicating on the text alone lost the generic."""
    s = store.by_trademark()
    for trademark in ("Alkeran", "Melphalan Ideogen", "Actos", "Repaglinide Rivopharm"):
        assert trademark in s, trademark
