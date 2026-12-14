"""The endpoint backend, including the paths a successful run never takes."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from limitatio_compile.compiler import remote

OK = json.dumps({"choices": [{"message": {"content": '{"conditions": []}'}}]}).encode()


def serve(handler):
    """A throwaway endpoint on a free port. Threading, because the client sends
    eight requests at once and a single-threaded server resets them."""
    # The default listen backlog is 5, and the client opens eight connections
    # at once -- twenty in one of these tests -- so the kernel resets the rest
    # and the failure looks like a client bug. It is not.
    class Q(ThreadingHTTPServer):
        request_queue_size = 128

    srv = Q(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_port}/v1"


def reply(self, code=200, body=OK):
    self.send_response(code)
    self.send_header("Content-Type", "application/json")
    self.send_header("Content-Length", str(len(body)))
    self.end_headers()
    self.wfile.write(body)


def ask(url, n=1):
    return remote.generate([[{"role": "user", "content": "x"}]] * n, url, "m", {"type": "object"}, 64)


def test_a_missing_key_stops_the_run(monkeypatch):
    monkeypatch.delenv(remote.KEY, raising=False)
    with pytest.raises(SystemExit, match=remote.KEY):
        ask("http://127.0.0.1:1/v1")


def test_concurrent_answers_come_back_in_order(monkeypatch):
    monkeypatch.setenv(remote.KEY, "t")

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_POST(self):
            i = json.loads(self.rfile.read(int(self.headers["Content-Length"])))["messages"][0]["content"]
            reply(self, body=json.dumps({"choices": [{"message": {"content": i}}]}).encode())

    srv, url = serve(H)
    got = remote.generate([[{"role": "user", "content": str(i)}] for i in range(20)],
                          url, "m", {"type": "object"}, 64)
    srv.shutdown()
    assert got == [str(i) for i in range(20)], "order is the contract, not a convenience"


def test_a_server_that_rejects_the_schema_falls_back(monkeypatch):
    """vLLM constrains the logits and an invalid field is unreachable. A server
    that refuses `json_schema` leaves the answer only probably well-formed,
    which the salvage in `_conditions` already assumes -- but the run must not
    simply fail."""
    monkeypatch.setenv(remote.KEY, "t")
    seen = []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append(body["response_format"]["type"])
            if body["response_format"]["type"] == "json_schema":
                reply(self, 400, b'{"detail":"response_format not supported"}')
            else:
                reply(self)

    srv, url = serve(H)
    got = ask(url)
    srv.shutdown()
    assert seen == ["json_schema", "json_object"], "it tries the constraint first"
    assert got == ['{"conditions": []}']


def test_rate_limiting_is_retried(monkeypatch):
    monkeypatch.setenv(remote.KEY, "t")
    calls = []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            calls.append(1)
            reply(self, 429, b"slow down") if len(calls) < 3 else reply(self)

    srv, url = serve(H)
    got = ask(url)
    srv.shutdown()
    assert len(calls) == 3 and got == ['{"conditions": []}']


def test_a_dropped_connection_is_retried(monkeypatch):
    """The failure that cost a whole paid run. A dropped socket raises
    RemoteDisconnected, which is a ConnectionResetError and a BadStatusLine and
    therefore not a URLError, so it used to escape the retry loop entirely and
    take all fifty blocks with it."""
    monkeypatch.setenv(remote.KEY, "t")
    calls = []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            calls.append(1)
            if len(calls) < 3:
                self.close_connection = True   # answer nothing at all
                return
            reply(self)

    srv, url = serve(H)
    got = ask(url)
    srv.shutdown()
    assert len(calls) == 3 and got == ['{"conditions": []}']


def test_an_unrecoverable_status_names_the_endpoint(monkeypatch):
    monkeypatch.setenv(remote.KEY, "t")

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            reply(self, 403, b'{"detail":"no credit"}')

    srv, url = serve(H)
    with pytest.raises(RuntimeError, match="403"):
        ask(url)
    srv.shutdown()
