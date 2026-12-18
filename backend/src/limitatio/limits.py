"""A cap on how large a request body may be.

The largest legitimate case is a few kilobytes. Without a cap, a 48 MB body was
accepted and parsed, and 2,000 nested brackets reached Python's recursion limit
and escaped as a 500. Both are the same hole, so one control closes them.

Checking Content-Length alone would be shorter, but an attacker sends chunked
without it, so the body is counted as it arrives and replayed to the app.
"""

from starlette.types import ASGIApp, Message, Receive, Scope, Send

MAX_BODY = 256 * 1024


class BodyLimit:
    def __init__(self, app: ASGIApp, max_bytes: int = MAX_BODY) -> None:
        self.app, self.max_bytes = app, max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        declared = int(dict(scope["headers"]).get(b"content-length") or 0)
        if declared > self.max_bytes:
            return await self._refuse(send)

        body, more = b"", True
        while more:
            msg = await receive()
            if msg["type"] != "http.request":
                break
            body += msg.get("body", b"")
            more = msg.get("more_body", False)
            if len(body) > self.max_bytes:
                return await self._refuse(send)

        done = False

        async def replay() -> Message:
            """Hand the buffered body over once, then get out of the way.

            Answering a second call with a fabricated `http.disconnect` looked
            harmless and was not: a response that listens for the client
            hanging up -- `FileResponse`, so every static asset -- read it as
            the client gone and cancelled itself mid-send, 200 with an empty
            body. The real receive blocks until the client actually leaves.
            """
            nonlocal done
            if done:
                return await receive()
            done = True
            return {"type": "http.request", "body": body, "more_body": False}

        await self.app(scope, replay, send)

    async def _refuse(self, send: Send) -> None:
        await send(
            {
                "type": "http.response.start",
                "status": 413,
                "headers": [(b"content-type", b"application/json")],
            }
        )
        await send(
            {
                "type": "http.response.body",
                "body": b'{"detail":"request body too large"}',
            }
        )
