"""An OpenAI-compatible endpoint as the model backend, instead of local vLLM.

Apertus-70B is ~140 GB in bf16 and ~37 GB at 4 bits, against a 22 GB home
quota and 23 GB free on the only node with enough memory to hold it, so it
is more than the hardware to hand can hold. It is hosted, and a full eval over
the annotated set is about a quarter of a dollar, so the endpoint is the only
way to answer whether the 8B's failures are its size.

The endpoint speaks the OpenAI protocol, so the official client speaks it for
us: it owns the auth header, the JSON, the timeouts and the retry policy. This
module used to hand-roll all of that over urllib, and the retry loop is exactly
where that went wrong -- `RemoteDisconnected` is a `ConnectionResetError` and a
`BadStatusLine` and neither is a `URLError`, so one dropped socket escaped the
loop and cost a whole paid 50-block run. `max_retries` does not have that bug.

The key comes from LIMITATIO_API_KEY and never from experiments.toml, which is
committed.
"""

import concurrent.futures
import os

import openai

KEY = "LIMITATIO_API_KEY"
# The endpoint sits behind Cloudflare, which answers a default client signature
# with 403 and error code 1010 -- a refusal based on the client, not the token.
# urllib introducing itself as "Python-urllib/3.12" is what first tripped it,
# and httpx under the SDK would introduce itself no better, so the honest name
# is pinned here rather than left to whatever ships underneath.
AGENT = "limitatio/0.1 (+https://github.com/tremgan/limitatio)"
# Connection errors, 408, 409, 429 and 5xx, with the SDK's own exponential
# backoff and jitter. Four attempts total, which is what the hand-rolled loop
# did.
RETRIES = 3
TIMEOUT = 180.0


def _client(base: str, key: str) -> openai.OpenAI:
    return openai.OpenAI(base_url=base, api_key=key, timeout=TIMEOUT,
                         max_retries=RETRIES, default_headers={"User-Agent": AGENT})


def _one(client: openai.OpenAI, conv: list, model: str, schema: dict, out: int) -> str:
    """One answer. Schema-constrained if the endpoint supports it.

    A server running vLLM honours json_schema and constrains the logits, which
    is the same guarantee as the local backend. If it rejects the field we fall
    back to json_object: the answer is then only probably well-formed, which is
    what `_conditions` and its salvage already assume.
    """
    # `max_tokens` and not `max_completion_tokens`: the server is vLLM speaking
    # the OpenAI protocol, not OpenAI, and a budget it does not recognise is
    # silently ignored rather than refused. An ignored output budget is how 17
    # of 50 blocks were lost once already.
    kw = {"model": model, "messages": conv, "temperature": 0, "seed": 0,
          "max_tokens": out}
    formats = [
        {"type": "json_schema",
         "json_schema": {"name": "conditions", "schema": schema, "strict": True}},
        {"type": "json_object"},
    ]
    for i, fmt in enumerate(formats):
        try:
            answer = client.chat.completions.create(response_format=fmt, **kw)
            return answer.choices[0].message.content or ""
        except openai.BadRequestError:
            # the schema field is the one thing worth retrying differently, and
            # only once: a 400 on the plain json_object form is a real 400
            if i == len(formats) - 1:
                raise
        except openai.APIStatusError as e:
            raise RuntimeError(f"{e.status_code} from {client.base_url}: "
                               f"{str(e.body)[:200]}") from e
    return ""


def generate(convs: list[list], base: str, model: str, schema: dict, out: int,
             workers: int = 8) -> list[str]:
    """Raw answers in the order asked, the same contract as a vLLM batch."""
    key = os.environ.get(KEY)
    if not key:
        raise SystemExit(f"{KEY} is not set; the endpoint needs a bearer token")
    client = _client(base, key)
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(lambda c: _one(client, c, model, schema, out), convs))
