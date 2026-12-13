"""Delta Lake as the system of record for compiled predicates.

Why a lakehouse table for 2,255 rows, which is not scale: the data is a monthly
regulatory feed where the question that matters is what changed between two
publications, and where a case has to be evaluated against the text that was in
force on the treatment date. That is slowly-changing-dimension data, and MERGE
plus time travel is the thing Delta is actually for.

Written through delta-rs, so there is no Spark, no JVM and no cluster. The same
code writes a local path for development and ADLS Gen2 in Azure, and Databricks
reads the result. Set LIMITATIO_LAKE to an abfss:// URI to point it at storage.

The serving tier never reads this table. It consumes the export below, because
a request-time query against a lakehouse would trade a guarantee for a network
call.
"""

import datetime as dt
import gzip
import hashlib
import json
import os
import pathlib

import pyarrow as pa
from deltalake import DeltaTable, write_deltalake
from deltalake.exceptions import TableNotFoundError
from limitatio_core.paths import data_dir
from limitatio_core.schema import Limitatio

TABLE = "predicates"
RAW_TABLE = "sl_raw"


def lake_uri() -> str:
    """Local by default, so the project runs with no cloud account at all."""
    return os.environ.get("LIMITATIO_LAKE", str(data_dir() / "lake"))


def table_uri(name: str = TABLE) -> str:
    base = lake_uri()
    return f"{base.rstrip('/')}/{name}"


def to_raw_rows(blocks: list[dict], month: str) -> list[dict]:
    """Bronze: the exact HTML the authority served, one row per block per
    publication.

    This is the audit anchor and the reason the snapshot does not need to sit in
    the repository. Spans are verified against the plain text derived from this
    HTML, so without it a compile from a year ago cannot be re-checked against
    its own input. It is also what made the greedy tag-stripping bug visible:
    the plain text alone does not show what was eaten.
    """
    now = dt.datetime.now(dt.UTC).isoformat()
    return [
        {
            "publication_month": month,
            "pulled_at": now,
            "trademark": b.get("trademark") or "",
            "mpid": b.get("mpid") or "",
            "dosage": b.get("dosage"),
            "indication_code": b.get("indication_code") or "",
            "valid_from": b.get("valid_from"),
            "valid_to": b.get("valid_to"),
            "description_html": b.get("description") or "",
            "html_hash": text_hash(b.get("description") or ""),
        }
        for b in blocks
    ]


def upsert_raw(blocks: list[dict], month: str, uri: str | None = None) -> int:
    """Append this publication to the bronze table, idempotently.

    Never prunes. Bronze is history: a block that left the Spezialitaetenliste
    stays on the record under the month it was last published.
    """
    uri = uri or table_uri(RAW_TABLE)
    source = pa.Table.from_pylist(to_raw_rows(blocks, month))
    try:
        dt_tbl = DeltaTable(uri)
    except TableNotFoundError:
        write_deltalake(uri, source, mode="error")
        return DeltaTable(uri).version()

    (
        dt_tbl.merge(
            source,
            predicate=(
                "t.publication_month = s.publication_month "
                "AND t.mpid = s.mpid "
                "AND t.indication_code = s.indication_code "
                "AND t.html_hash = s.html_hash"
            ),
            source_alias="s",
            target_alias="t",
        )
        .when_not_matched_insert_all()
        .execute()
    )
    return DeltaTable(uri).version()


def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def to_rows(lims: list[Limitatio], month: str, compiler: str) -> list[dict]:
    """One row per predicate. Flattened columns for querying, plus the exact
    payload so a row reconstructs a Limitatio without a second source."""
    rows = []
    for x in lims:
        rows.append(
            {
                # The merge key is (trademark, indication_code, text_hash).
                # 52 texts are shared verbatim between a brand and its
                # generics with no indication code, so the trademark is part of
                # the rule's identity.
                "indication_code": x.indication_code or "",
                "text_hash": text_hash(x.text),
                "trademark": x.trademark,
                "valid_from": x.valid_from,
                "valid_to": x.valid_to,
                "text": x.text,
                "n_conditions": len(x.entry.of) if x.entry else 0,
                "requires_cost_approval": x.requires_cost_approval,
                "transmit_code": x.transmit_code,
                "n_obligations": len(x.obligations),
                "n_payment": len(x.payment),
                "n_cross_refs": len(x.cross_refs),
                "snapshot_month": month,
                "compiler": compiler,
                "payload": x.model_dump_json(),
            }
        )
    return rows


MIN_SOURCE_RATIO = 0.8


def upsert(rows: list[dict], uri: str | None = None, prune: bool = True) -> int:
    """MERGE on the rule identity, so an unchanged Limitatio does not churn and
    a changed one lands as a new Delta version. Returns the table version.

    With prune, rules absent from this publication are deleted, which is how a
    delisting shows up: the preparation left the Spezialitaetenliste, so there
    is no coverage any more. Delta keeps the old version, so the rule is still
    readable at the date it applied.

    A truncated pull would otherwise empty the table, so a source smaller than
    MIN_SOURCE_RATIO of the current table refuses to prune.
    """
    uri = uri or table_uri()
    source = pa.Table.from_pylist(rows)
    try:
        dt = DeltaTable(uri)
    except TableNotFoundError:
        write_deltalake(uri, source, mode="error")
        return DeltaTable(uri).version()

    if prune:
        current = dt.to_pyarrow_table(engine="datafusion").num_rows
        if current and len(rows) < current * MIN_SOURCE_RATIO:
            raise ValueError(
                f"refusing to prune: source has {len(rows)} rows against {current} in the table, "
                f"below {MIN_SOURCE_RATIO:.0%}. Pass prune=False if the shrink is real."
            )

    merge = (
        dt.merge(
            source,
            predicate=(
                "t.trademark = s.trademark "
                "AND t.indication_code = s.indication_code "
                "AND t.text_hash = s.text_hash"
            ),
            source_alias="s",
            target_alias="t",
        )
        .when_matched_update_all()
        .when_not_matched_insert_all()
    )
    if prune:
        merge = merge.when_not_matched_by_source_delete()
    merge.execute()
    return DeltaTable(uri).version()


def changed_between(v_old: int, v_new: int, uri: str | None = None) -> list[dict]:
    """Rules whose text changed, appeared or disappeared between two versions.

    This is the question the lakehouse exists to answer, and it is time travel
    rather than a diff of two files.
    """
    uri = uri or table_uri()

    def snap(v: int) -> dict[tuple[str, str], set[str]]:
        t = DeltaTable(uri, version=v).to_pyarrow_table(engine="datafusion")
        out: dict[tuple[str, str], set[str]] = {}
        for r in t.to_pylist():
            out.setdefault((r["trademark"], r["indication_code"]), set()).add(r["text_hash"])
        return out

    old, new = snap(v_old), snap(v_new)
    changes = []
    for key in sorted(set(old) | set(new)):
        trademark, code = key
        if key not in old:
            changes.append({"change": "added", "trademark": trademark, "indication_code": code})
        elif key not in new:
            changes.append({"change": "removed", "trademark": trademark, "indication_code": code})
        elif old[key] != new[key]:
            changes.append({"change": "retext", "trademark": trademark, "indication_code": code})
    return changes


def export(lims: list[Limitatio], path: pathlib.Path) -> pathlib.Path:
    """The serving artifact: gzipped JSON, read by limitatio.store.

    Derived from the table, never the other way round, and small enough that the
    serving image carries it rather than fetching it.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps([x.model_dump() for x in lims], ensure_ascii=False, separators=(",", ":"))
    with gzip.open(path, "wt", encoding="utf-8") as f:
        f.write(payload)
    return path


def history(uri: str | None = None) -> list[dict]:
    dt = DeltaTable(uri or table_uri())
    return [
        {"version": h.get("version"), "operation": h.get("operation"), "timestamp": h.get("timestamp")}
        for h in dt.history()
    ]
