"""FastAPI surface. No model credentials live here: compiling happens offline,
so request time is pure predicate evaluation.
"""

import functools
import pathlib

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from . import baseline, pull
from .evaluate import report
from .schema import Case, Limitatio

DATA = pathlib.Path(__file__).parent.parent.parent / "data"

app = FastAPI(title="proviso", description=__doc__)


@functools.lru_cache(maxsize=1)
def store() -> dict[str, list[Limitatio]]:
    """trademark -> its limitation blocks, compiled."""
    out: dict[str, list[Limitatio]] = {}
    for b in pull.blocks(pull.load(pull.latest(DATA))):
        lim = baseline.compile_block(b)
        bucket = out.setdefault(lim.trademark, [])
        if not any(x.indication_code == lim.indication_code and x.text == lim.text for x in bucket):
            bucket.append(lim)
    return out


def _general(blocks: list[Limitatio]) -> Limitatio | None:
    """The "für alle vergütungspflichtigen Indikationen" header block, whose
    duties apply on top of whichever indication block matches."""
    return next((b for b in blocks if (b.indication_code or "").endswith(".XX")), None)


class CheckRequest(BaseModel):
    trademark: str
    indication_code: str | None = None
    case: Case


@app.post("/check")
def check(req: CheckRequest) -> dict:
    blocks = store().get(req.trademark)
    if not blocks:
        raise HTTPException(404, f"no limitation on the SL for {req.trademark!r}")

    gen = _general(blocks)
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
        "entitled": any(r["verdict"] == "satisfied" for r in results),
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
    for trademark, blocks in store().items():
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


@app.get("/healthz")
def healthz() -> dict:
    s = store()
    return {"trademarks": len(s), "blocks": sum(len(v) for v in s.values())}
