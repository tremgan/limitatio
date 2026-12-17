import json
import pathlib
import re

import pytest
from fastapi.testclient import TestClient
from limitatio.api import app

ROOT = pathlib.Path(__file__).parent.parent
client = TestClient(app)


def test_healthz_reports_what_is_being_served(served):
    """Which publication and which compiler produced it. The filename used to
    carry this; a database has to be asked, and answers per compiler."""
    d = client.get("/healthz").json()
    assert d["snapshot"] == "2026-12"
    assert d["trademarks"] > 10 and d["blocks"] > 50
    assert d["compilers"]["baseline"] == d["blocks"]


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
    for trademark in ("Alkeran", "Melphalan Ideogen", "Actos", "Repaglinide Rivopharm"):
        assert served.find(trademark), trademark


STATIC = ROOT / "serve" / "src" / "limitatio" / "static"
# The page is built by vite from frontend/ into the serving package, so it is
# absent in a checkout that has not run `npm run build`. Skipping is honest
# there; CI builds first, so these run where it matters.
built = pytest.mark.skipif(
    not (STATIC / "index.html").exists(),
    reason="no built page: run `npm run build` in frontend/",
)


@built
def test_the_page_and_its_assets_are_served_from_the_package(served):
    """The markup left Python, so nothing fails at import if it goes missing:
    the wheel and the image have to carry static/ or `/` 500s at request time.

    Every asset the document names is fetched rather than assumed, because a
    bundle is content-hashed: a stale index.html pointing at a hash the build
    no longer wrote is a blank page with a 404 in the console and a 200 on `/`.
    """
    page = client.get("/")
    assert page.status_code == 200
    assert "text/html" in page.headers["content-type"]
    assert 'id="app"' in page.text, "the mount point the bundle looks for"

    assets = re.findall(r'(?:src|href)="(/static/[^"]+)"', page.text)
    assert assets, "the document names no bundle"
    for href in assets:
        r = client.get(href)
        assert r.status_code == 200 and r.content, href


@built
def test_the_page_survives_the_build(served):
    """What a reader must see is in the bundle, not in the markup.

    The document is now a mount point and two script tags, so "the page says
    X" cannot be checked against the HTML any more. A build that silently
    emitted an empty chunk would still serve a 200 and a valid-looking
    document, and the caveat and the endpoints are what would be missing.
    """
    page = client.get("/").text
    js = "".join(
        client.get(h).text for h in re.findall(r'src="(/static/[^"]+\.js)"', page)
    )
    for token in ("Synthetic cases only", "/check", "/preparations", "/healthz"):
        assert token in js, f"the bundle lost {token!r}"


@built
def test_both_routes_serve_one_document(served):
    """`/demo` is the same bytes as `/`: the client picks its page from
    `location.pathname`. Two files is how the worked examples drifted from the
    form they are supposed to demonstrate."""
    assert client.get("/demo").text == client.get("/").text


@built
def test_the_tooltip_and_the_outcome_glyph_do_not_share_a_pseudo_element():
    """A marked clause carries both a tooltip and a verdict glyph, and one
    `::after` cannot hold both: whichever rule wins erases the other, which is
    how hovering a highlight used to drop the glyph the verdict is read from.

    The tooltip is the native `title` attribute now, so the collision needs a
    second `content` rule to come back. Asserted against the built sheet, since
    that is what the browser receives.
    """
    css = "".join(
        (STATIC / "assets" / f.name).read_text(encoding="utf-8")
        for f in (STATIC / "assets").glob("*.css")
    )
    after = [
        sel.strip()
        for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css)
        if "content:" in body
        for sel in selectors.split(",")
        if sel.strip().startswith("mark") and "::after" in sel
    ]
    assert not after, f"a mark writes content to ::after again: {after}"


def test_a_block_carries_the_prose_its_spans_were_cut_from(served):
    """The page marks each clause inside its block, which needs the block's own
    text. Every span has to be a literal substring of it -- that is what
    `spans.verify` guarantees at compile time, and the markup is that guarantee
    made visible, so a span the text does not contain means the artifact lies."""
    r = client.post("/check", json={"trademark": "Cabometyx",
                                    "case": {"age_years": 61, "line_of_therapy": 2}})
    assert r.status_code == 200
    body = r.json()
    assert body["source"].startswith("https://sl.bag.admin.ch/sl?"), "the published entry"
    assert "Cabometyx" in body["source"]
    assert body["blocks"], "the fixture compiles at least one Cabometyx block"
    for b in body["blocks"]:
        assert b["text"], b["indication_code"]
        for clause in b["violated"] + b["missing"]:
            assert clause["span"] in b["text"], f"{clause!r} is not in its own block"
            assert clause["kind"], "a clause reports which kind read it"
