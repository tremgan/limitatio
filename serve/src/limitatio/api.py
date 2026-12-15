"""FastAPI surface. No model credentials live here: compiling happens offline,
so request time is pure predicate evaluation.
"""

import pathlib
from urllib.parse import quote

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from limitatio_core.evaluate import report
from limitatio_core.schema import Case
from pydantic import BaseModel

from . import store
from .limits import BodyLimit

STATIC = pathlib.Path(__file__).parent / "static"

app = FastAPI(title="limitatio", description=__doc__)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.middleware("http")
async def revalidate_assets(request: Request, call_next):
    """Ask the browser to check before reusing a stylesheet or a script.

    `StaticFiles` sends an ETag and no `Cache-Control`, so a browser caches
    heuristically and can serve a page that is several deploys old while the
    server is current -- which is indistinguishable, from the outside, from a
    deploy that did not happen. `no-cache` is revalidate, not `no-store`: the
    ETag still answers 304 and nothing is re-downloaded unless it changed.
    """
    response = await call_next(request)
    if request.url.path.startswith("/static/"):
        response.headers["cache-control"] = "no-cache"
    return response
# The artifact is derived from an open federal source and the deployment serves
# synthetic cases only, so there is nothing here to protect with an origin.
app.add_middleware(
    CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"]
)
app.add_middleware(BodyLimit)


@app.exception_handler(RequestValidationError)
def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
    """Report what was wrong without quoting the offending value back.

    FastAPI's own handler echoes the input, and a NaN dose then crashed the
    handler itself on serialisation: the rejection became a 500. Naming the
    field and the reason is enough, and it stops arbitrary input round-tripping
    through the error path.
    """
    return JSONResponse(
        status_code=422,
        content={
            "detail": [
                {"loc": e.get("loc", []), "msg": e.get("msg", ""), "type": e.get("type", "")}
                for e in exc.errors()
            ]
        },
    )


@app.exception_handler(RecursionError)
def _too_deep(_: Request, __: RecursionError) -> JSONResponse:
    """Nested JSON deep enough to exhaust the parser's stack. Small enough to
    pass the body limit, so it needs its own answer rather than a 500."""
    return JSONResponse(status_code=400, content={"detail": "json nested too deeply"})


class CheckRequest(BaseModel):
    trademark: str
    indication_code: str | None = None
    case: Case


@app.post("/check")
def check(req: CheckRequest) -> dict:
    blocks = store.find(req.trademark)
    if not blocks:
        raise HTTPException(404, f"no limitation on the SL for {req.trademark!r}")

    gen = store.general(blocks)
    targets = [b for b in blocks if b.entry and b.entry.of]
    if req.indication_code:
        targets = [b for b in targets if b.indication_code == req.indication_code]
        if not targets:
            raise HTTPException(404, f"no block {req.indication_code!r} for {req.trademark!r}")

    results = []
    for b in targets:
        r = report(b.entry, req.case)
        results.append(
            {
                "indication_code": b.indication_code,
                "valid_from": b.valid_from,
                "valid_to": b.valid_to,
                # The prose the spans were cut from, so a client can show the
                # clause in its block instead of a sentence with no context.
                # Every span in `violated` and `missing` is a literal substring
                # of this, which is what `spans.verify` guarantees at compile
                # time -- the page marking them up is that guarantee made
                # visible rather than a second search.
                "text": b.text,
                **r,
                "requires_cost_approval": b.requires_cost_approval
                or bool(gen and gen.requires_cost_approval),
                "transmit_code": b.transmit_code or b.indication_code,
                "obligations": [o.span for o in b.obligations + (gen.obligations if gen else [])],
                "cross_refs": [x.span for x in b.cross_refs],
            }
        )
    return {
        "trademark": req.trademark,
        # The official entry, so a verdict can be read against the published
        # source. www.spezialitaetenliste.ch 301s here, and the page takes the
        # preparation name as a query.
        "source": "https://sl.bag.admin.ch/sl?searchType=Preparation&searchValue="
        + quote(req.trademark),
        # "no violation found among the conditions that were compiled", which is
        # weaker than "coverage holds". The artifact says which publication and
        # which compiler produced that claim.
        "entitled": any(r["verdict"] == "satisfied" for r in results),
        "artifact": store.latest_artifact().name,
        "blocks": results,
    }


class QualifyRequest(BaseModel):
    case: Case
    include_unknown: bool = False


@app.post("/qualifying")
def qualifying(req: QualifyRequest) -> dict:
    """Which preparations' Limitationes does this case satisfy?

    This is the Art. 71a test that no alternative is available on the SL, and
    it is a linear scan over the compiled predicates with no model involved.
    """
    want = {"satisfied", "unknown"} if req.include_unknown else {"satisfied"}
    hits = []
    for trademark, blocks in store.by_trademark().items():
        for b in blocks:
            if not (b.entry and b.entry.of):
                continue
            r = report(b.entry, req.case)
            if r["verdict"] in want:
                hits.append(
                    {
                        "trademark": trademark,
                        "indication_code": b.indication_code,
                        "verdict": r["verdict"],
                        "missing": r["missing"],
                    }
                )
    return {"count": len(hits), "hits": sorted(hits, key=lambda h: h["trademark"])}


@app.get("/preparations")
def preparations(q: str = "", limit: int = 50) -> dict:
    """Which trademarks the artifact knows, so a caller can find one to ask about."""
    names = sorted(store.by_trademark())
    if q:
        needle = q.strip().lower()
        names = [n for n in names if needle in n.lower()]
    return {"count": len(names), "trademarks": names[:limit]}


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def index() -> str:
    """Read per request rather than at import: the page is a few kilobytes and
    the alternative is a stale copy in a process that restarts on deploy anyway."""
    return (STATIC / "index.html").read_text(encoding="utf-8")


@app.get("/demo", response_class=HTMLResponse, include_in_schema=False)
def demo() -> str:
    """Three worked patients, answered from the same artifact as `/check`.

    A separate page rather than a mode of the form: the form asks for fields,
    and the thing worth showing is the distance between a referral letter and
    those fields.
    """
    return (STATIC / "demo.html").read_text(encoding="utf-8")


@app.get("/healthz")
def healthz() -> dict:
    s = store.by_trademark()
    dropped = store.dropped()
    return {
        "artifact": store.latest_artifact().name,
        "trademarks": len(s),
        "blocks": sum(len(v) for v in s.values()),
        # Records the artifact carries that this build cannot read, which means
        # the compiled artifact predates the contract. Visible rather than
        # merely survivable: a dropped block answers as though the drug carried
        # no Limitatio at all.
        "unreadable": len(dropped),
        "unreadable_sample": sorted(set(dropped))[:5],
    }
