import json
import pathlib

import pytest
from fastapi.testclient import TestClient

from proviso.api import app

ROOT = pathlib.Path(__file__).parent.parent
pytestmark = pytest.mark.skipif(
    not (ROOT / "data" / "sl-2026-12.json.gz").exists(), reason="no snapshot"
)
client = TestClient(app)


def test_healthz_reports_a_loaded_corpus():
    d = client.get("/healthz").json()
    assert d["trademarks"] > 500 and d["blocks"] > 1000


def test_check_denies_the_walkthrough_case_on_both_blocks():
    fix = json.loads((ROOT / "eval" / "cases" / "cabometyx_post_io.json").read_text())
    r = client.post("/check", json={"trademark": "Cabometyx", "case": fix["case"]}).json()
    assert r["entitled"] is False
    codes = {b["indication_code"]: b["verdict"] for b in r["blocks"]}
    assert codes["20708.01"] == "violated"
    assert codes["20708.02"] == "violated"


def test_general_block_duty_is_merged_into_each_indication():
    fix = json.loads((ROOT / "eval" / "cases" / "cabometyx_post_io.json").read_text())
    r = client.post("/check", json={"trademark": "Cabometyx", "case": fix["case"]}).json()
    assert all(b["requires_cost_approval"] for b in r["blocks"])


def test_unknown_trademark_is_404():
    assert client.post("/check", json={"trademark": "Nichtexistent", "case": {}}).status_code == 404
