import json
import pathlib

from fastapi.testclient import TestClient
from limitatio.api import app

ROOT = pathlib.Path(__file__).parent.parent
client = TestClient(app)


def test_healthz_reports_the_loaded_artifact(served):
    d = client.get("/healthz").json()
    assert d["artifact"].startswith("predicates-")
    assert d["trademarks"] > 10 and d["blocks"] > 50


def test_check_denies_the_walkthrough_case_on_both_blocks(served):
    fix = json.loads((ROOT / "eval" / "cases" / "cabometyx_post_io.json").read_text())
    r = client.post("/check", json={"trademark": "Cabometyx", "case": fix["case"]}).json()
    assert r["entitled"] is False
    codes = {b["indication_code"]: b["verdict"] for b in r["blocks"]}
    assert codes["20708.01"] == "violated"
    assert codes["20708.02"] == "violated"


def test_general_block_duty_is_merged_into_each_indication(served):
    fix = json.loads((ROOT / "eval" / "cases" / "cabometyx_post_io.json").read_text())
    r = client.post("/check", json={"trademark": "Cabometyx", "case": fix["case"]}).json()
    assert all(b["requires_cost_approval"] for b in r["blocks"])


def test_unknown_trademark_is_404(served):
    assert client.post("/check", json={"trademark": "Nichtexistent", "case": {}}).status_code == 404


def test_generics_sharing_a_rule_text_each_resolve(served):
    """52 texts are shared verbatim between a brand and its generics with no
    indication code. Deduplicating on the text alone lost the generic."""
    s = served.by_trademark()
    for trademark in ("Alkeran", "Melphalan Ideogen", "Actos", "Repaglinide Rivopharm"):
        assert trademark in s, trademark


def test_the_page_and_its_assets_are_served_from_the_package(served):
    """The markup left Python, so nothing fails at import if it goes missing:
    the wheel and the image have to carry static/ or `/` 500s at request time."""
    page = client.get("/")
    assert page.status_code == 200
    assert "text/html" in page.headers["content-type"]
    assert "Synthetic cases only" in page.text
    for asset, token in (("/static/style.css", "--paper"), ("/static/app.js", "/check")):
        r = client.get(asset)
        assert r.status_code == 200 and token in r.text, asset
