"""Pydantic AI as the model backend, as an alternative to `remote.generate`.

Why it is worth a second backend at all: measured over the 50 annotated blocks,
a quarter of the condition objects the model wrote never validated -- 29 of
them omitted `any_of`, some named kinds the schema does not have. The endpoint
accepts `response_format` with strict true and ignores it, and answers
`json_object` with a 400, so nothing was constraining anything.

The one request shape it does honour is a tool call with the tool *named* in
`tool_choice`. `tools` alone returns prose about calling the tool; `required`
is silently ignored. Pydantic AI sends `required` and asserts on anything else,
so `NameTheTool` rewrites it on the way out, under the library and above the
socket. Everything else here is ordinary: one agent, one forced tool, the
answer validated into the same `Extracted` the other backend parses by hand.

Async because Pydantic AI is, and because `max_concurrency` then does what the
thread pool did.
"""

import asyncio
import json
import os

import httpx
from pydantic_ai import Agent
from pydantic_ai.messages import ToolCallPart
from pydantic_ai.models.openai import OpenAIChatModel, OpenAIChatModelSettings
from pydantic_ai.output import ToolOutput
from pydantic_ai.providers.openai import OpenAIProvider

from . import remote

TOOL = "record_conditions"


class NameTheTool(httpx.AsyncHTTPTransport):
    """`tool_choice: "required"` -> the named form this endpoint obeys.

    Pydantic AI will not emit the named form -- it asserts the value is one of
    its own literals -- and the endpoint will not act on anything else. Neither
    side is wrong about its own contract, so the translation goes between them.
    """

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if not request.content:
            return await super().handle_async_request(request)
        try:
            body = json.loads(request.content)
        except ValueError:
            return await super().handle_async_request(request)
        if body.get("tool_choice") == "required" and body.get("tools"):
            name = body["tools"][0]["function"]["name"]
            body["tool_choice"] = {"type": "function", "function": {"name": name}}
            raw = json.dumps(body).encode()
            headers = dict(request.headers)
            headers["content-length"] = str(len(raw))
            request = httpx.Request(request.method, request.url,
                                    headers=headers, content=raw)
        return await super().handle_async_request(request)


def _agent(system: str, out_type, model: str, base: str, out: int, retries: int):
    key = os.environ.get(remote.KEY)
    if not key:
        raise SystemExit(f"{remote.KEY} is not set; the endpoint needs a bearer token")
    client = httpx.AsyncClient(headers={"User-Agent": remote.AGENT},
                               timeout=remote.TIMEOUT, transport=NameTheTool())
    llm_model = OpenAIChatModel(
        model, provider=OpenAIProvider(base_url=base, api_key=key, http_client=client))
    agent = Agent(
        llm_model,
        output_type=ToolOutput(out_type, name=TOOL),
        instructions=system,
        retries=retries,
        model_settings=OpenAIChatModelSettings(temperature=0, seed=0, max_tokens=out),
    )
    return agent, client


def _raw(result) -> str:
    """The tool-call arguments as they arrived, for the audit.

    Validation happens inside the agent, so without this the only record of
    what the model wrote would be the part that happened to be well-formed.
    """
    for msg in reversed(result.all_messages()):
        for part in getattr(msg, "parts", []):
            if isinstance(part, ToolCallPart) and part.tool_name == TOOL:
                return part.args_as_json_str()
    return ""


async def _gather(units: list[str], agent, workers: int) -> list[tuple[object | None, str, dict]]:
    sem = asyncio.Semaphore(workers)

    async def one(unit: str):
        async with sem:
            try:
                r = await agent.run(unit)
            except Exception as e:  # noqa: BLE001
                # a unit that never validates is one unit lost, not the run
                return None, json.dumps({"error": f"{type(e).__name__}: {e}"}), {}
            u = r.usage()
            # `requests` above one means the answer failed validation and was
            # asked again, which is the only thing this backend can cost extra
            return r.output, _raw(r), {"requests": u.requests,
                                       "input_tokens": u.input_tokens,
                                       "output_tokens": u.output_tokens}

    return await asyncio.gather(*(one(u) for u in units))


def extract(units: list[str], system: str, out_type, model: str, base: str,
            out: int, workers: int = 8,
            retries: int = 2) -> list[tuple[object | None, str, dict]]:
    """Validated answers, their raw tool arguments and what they cost.

    Usage is returned rather than discarded because a retry is invisible
    otherwise: the answer list is one entry per unit either way, and the only
    sign that a unit was asked twice is `requests`.
    """
    if not units:
        return []

    async def run():
        agent, client = _agent(system, out_type, model, base, out, retries)
        try:
            return await _gather(units, agent, workers)
        finally:
            await client.aclose()

    return asyncio.run(run())
