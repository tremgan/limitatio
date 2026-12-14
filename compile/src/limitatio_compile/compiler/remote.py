"""An OpenAI-compatible endpoint as the model backend, instead of local vLLM.

Apertus-70B is ~140 GB in bf16 and ~37 GB at 4 bits, against a 22 GB home
quota and 23 GB free on the only node with enough memory to hold it, so it
is more than the hardware to hand can hold. It is hosted, and a full eval over
the annotated set is about a quarter of a dollar, so the endpoint is the only
way to answer whether the 8B's failures are its size.

stdlib only, deliberately: the point of this backend is to work in an
environment with no torch and no vllm, so it cannot pull them in through a
dependency. The key comes from LIMITATIO_API_KEY and never from
experiments.toml, which is committed.
"""

import concurrent.futures
import http.client
import json
import os
import time
import urllib.error
import urllib.request

KEY = "LIMITATIO_API_KEY"
# urllib introduces itself as "Python-urllib/3.12", and the endpoint sits
# behind Cloudflare, which answers that with 403 and error code 1010 -- a
# refusal based on the client signature, not on the token. Naming the client
# honestly is what it wants.
AGENT = "limitatio/0.1 (+https://github.com/tremgan/limitatio)"


def _post(url: str, body: dict, key: str, timeout: int = 180) -> dict:
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode(),
        headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": AGENT,
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def _one(conv: list, base: str, model: str, schema: dict, out: int, key: str) -> str:
    """One answer. Schema-constrained if the endpoint supports it.

    A server running vLLM honours json_schema and constrains the logits, which
    is the same guarantee as the local backend. If it rejects the field we fall
    back to json_object: the answer is then only probably well-formed, which is
    what `_conditions` and its salvage already assume.
    """
    body = {
        "model": model,
        "messages": conv,
        "temperature": 0,
        "seed": 0,
        "max_tokens": out,
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "conditions", "schema": schema, "strict": True},
        },
    }
    for attempt in range(4):
        try:
            return _post(base, body, key)["choices"][0]["message"]["content"] or ""
        except urllib.error.HTTPError as e:
            detail = e.read()[:200].decode(errors="replace")
            # the schema field is the one thing worth retrying differently
            if e.code == 400 and "response_format" in body:
                body["response_format"] = {"type": "json_object"}
                continue
            if e.code in (429, 500, 502, 503, 529) and attempt < 3:
                time.sleep(2**attempt)
                continue
            raise RuntimeError(f"{e.code} from {base}: {detail}") from e
        # RemoteDisconnected is a ConnectionResetError and a BadStatusLine, and
        # neither is a URLError, so the endpoint dropping one connection used to
        # escape every retry here and kill the whole run -- all 50 blocks of a
        # paid eval, for one dead socket out of some 450. Retrying the transport
        # is the whole point of this loop, so it catches the transport's own
        # exceptions too.
        except (urllib.error.URLError, TimeoutError, http.client.HTTPException,
                ConnectionError, OSError):
            if attempt == 3:
                raise
            time.sleep(2**attempt)
    return ""


def generate(convs: list[list], base: str, model: str, schema: dict, out: int,
             workers: int = 8) -> list[str]:
    """Raw answers in the order asked, the same contract as a vLLM batch."""
    key = os.environ.get(KEY)
    if not key:
        raise SystemExit(f"{KEY} is not set; the endpoint needs a bearer token")
    url = base.rstrip("/") + "/chat/completions"
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(lambda c: _one(c, url, model, schema, out, key), convs))
