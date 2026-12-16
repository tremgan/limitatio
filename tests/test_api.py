import json
import pathlib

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


def test_the_page_and_its_assets_are_served_from_the_package(served):
    """The markup left Python, so nothing fails at import if it goes missing:
    the wheel and the image have to carry static/ or `/` 500s at request time."""
    page = client.get("/")
    assert page.status_code == 200
    assert "text/html" in page.headers["content-type"]
    assert "Synthetic cases only" in page.text
    # A token the sheet has whatever palette it carries: pinning a colour
    # variable made a restyle fail a test about delivery.
    for asset, token in (("/static/style.css", ":root"), ("/static/app.js", "/check")):
        r = client.get(asset)
        assert r.status_code == 200 and token in r.text, asset


def test_every_element_the_client_reaches_for_exists_in_the_markup():
    """The page is three files now, so a renamed id is a silent breakage: the
    handler throws in the browser and the form stops submitting with nothing in
    the server log. Cheap to check and it caught nothing only because the split
    was done in one pass."""
    import re

    static = pathlib.Path(__file__).parent.parent / "serve" / "src" / "limitatio" / "static"
    shared = (static / "render.js").read_text(encoding="utf-8")
    for page, script in (("index.html", "app.js"), ("demo.html", "demo.js")):
        html = (static / page).read_text(encoding="utf-8")
        js = (static / script).read_text(encoding="utf-8") + shared
        # The markup's ids, plus the ones the script writes into its own
        # templates: both are real, and a rename of either is the breakage.
        ids = set(re.findall(r'id="([\w-]+)"', html)) | set(re.findall(r'id="([\w-]+)"', js))
        wanted = {i for i in re.findall(r'\$\("([\w-]+)"\)', js) if "${" not in i}
        assert wanted <= ids, f"{script} reads elements {page} does not have: {wanted - ids}"
    demo = (static / "demo.html").read_text(encoding="utf-8") \
        + (static / "demo.js").read_text(encoding="utf-8")
    assert 'id="run"' in demo, "the demo's evaluate button"


def test_the_tooltip_and_the_outcome_glyph_do_not_share_a_pseudo_element():
    """A marked clause carries both `data-tip` and `is-violated`, and one
    `::after` cannot hold the tooltip and the cross at once: whichever rule wins
    erases the other, which is how hovering a highlight used to drop the glyph
    the verdict is read from."""
    import re

    css = (pathlib.Path(__file__).parent.parent / "serve" / "src" / "limitatio"
           / "static" / "style.css").read_text(encoding="utf-8")
    # Every rule that writes `content` on something a mark matches, by which
    # pseudo-element it writes it to.
    used = {}
    for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        if "content:" not in body:
            continue
        for sel in selectors.split(","):
            sel = sel.strip()
            for base, pseudo in re.findall(r"^(.*?)(::before|::after)$", sel):
                if base.startswith(("mark", "[data-tip]")):
                    used.setdefault(pseudo, set()).add(sel)
    assert len(used) == 2, f"both pseudo-elements are in play: {used}"
    for pseudo, rules in used.items():
        kinds = {"tip" if "data-tip" in r else "glyph" for r in rules}
        assert len(kinds) == 1, f"{pseudo} is written by both the tooltip and the glyph: {rules}"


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
