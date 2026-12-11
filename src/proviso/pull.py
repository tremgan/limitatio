"""Pull the Spezialitaetenliste from the BAG ePL public API into a dated snapshot.

Open, no auth. Pages are 1-indexed (page=0 is a 400) and `size` silently caps
at 100, so the full list is 34 pages and about 7 MB. Committing the gzipped
snapshot is deliberate: a new month is a new file, so `git diff` shows exactly
which Limitationes moved.
"""

import argparse
import datetime as dt
import gzip
import json
import os
import pathlib
import time
import urllib.request

API = "https://epl.bag.admin.ch/api/sl/public/medicinal-products"
FILTERS = f"{API}/filters"
# urllib's default User-Agent is refused by the gateway.
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; proviso)", "Accept": "application/json"}
PAGE_SIZE = 100


def data_dir() -> pathlib.Path:
    """Where snapshots live. Relative to the working directory, so this works
    the same installed as a wheel or checked out, unlike a path built from
    __file__."""
    return pathlib.Path(os.environ.get("PROVISO_DATA", "data"))


def _get(url: str, timeout: int = 60) -> dict:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def fetch_all(pause: float = 0.2) -> list[dict]:
    items: list[dict] = []
    page = 1
    while True:
        d = _get(f"{API}?page={page}&size={PAGE_SIZE}")
        batch = d.get("items") or []
        if not batch:
            break
        items += batch
        if len(items) >= d["total"]:
            break
        page += 1
        time.sleep(pause)
    return items


def fetch_filters() -> dict:
    """Controlled vocabularies, including the whole ATC tree, in one call."""
    return _get(FILTERS, timeout=120)


def snapshot(outdir: pathlib.Path, month: str | None = None) -> pathlib.Path:
    month = month or dt.date.today().strftime("%Y-%m")
    outdir.mkdir(parents=True, exist_ok=True)
    path = outdir / f"sl-{month}.json.gz"
    items = fetch_all()
    with gzip.open(path, "wt", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, sort_keys=True)
    return path


def load(path: pathlib.Path) -> list[dict]:
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return json.load(f)


def latest(outdir: pathlib.Path) -> pathlib.Path:
    files = sorted(outdir.glob("sl-*.json.gz"))
    if not files:
        raise FileNotFoundError(f"no snapshot in {outdir}; run `python -m proviso.pull`")
    return files[-1]


def blocks(items: list[dict]) -> list[dict]:
    """Flatten to one record per limitation block, carrying its product context."""
    out = []
    for tm in items:
        for mp in tm.get("medicinalProducts") or []:
            for lim in mp.get("limitations") or []:
                out.append(
                    {
                        "trademark": tm.get("trademark"),
                        "mpid": mp.get("mpid"),
                        "dosage": mp.get("dosageFormAndStrength"),
                        "indication_code": lim.get("indication"),
                        "valid_from": lim.get("validFrom"),
                        "valid_to": lim.get("validTo"),
                        "description": lim.get("description") or "",
                    }
                )
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default=data_dir(), type=pathlib.Path)
    ap.add_argument("--month", default=None, help="YYYY-MM, defaults to today")
    a = ap.parse_args()
    path = snapshot(a.out, a.month)
    print(f"{path}  {path.stat().st_size / 1e6:.1f} MB  {len(blocks(load(path)))} limitation blocks")


if __name__ == "__main__":
    main()
