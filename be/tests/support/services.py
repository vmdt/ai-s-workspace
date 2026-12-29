"""A local HTTP server in place of the search and AI services, and the shapes of their answers."""

import json
import os
import threading
import traceback
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest

MODEL = "claude-opus-5-6"


@dataclass(frozen=True)
class Received:
    method: str
    path: str
    headers: dict[str, str]
    body: bytes

    def json(self) -> Any:
        return json.loads(self.body)


@dataclass(frozen=True)
class Answer:
    status: int = 200
    body: bytes = b""
    content_type: str = "application/json"
    headers: dict[str, str] = field(default_factory=dict)
    # Seconds of silence before anything is sent.
    delay: float = 0
    # Seconds between two bytes of the body. 0 sends it at once.
    byte_every: float = 0
    # Close the connection without answering.
    drop: bool = False


Respond = Callable[[Received], Answer]


def json_answer(value: object, status: int = 200) -> Answer:
    return Answer(status, json.dumps(value).encode())


def search_answer(*results: object) -> Answer:
    """What Geekflare answers."""
    return json_answer({"data": list(results)})


def claude_message(*texts: str, stop_reason: str | None = "end_turn", model: str = MODEL) -> Answer:
    """What Claude answers: one text block for each of `texts`."""
    return json_answer(
        {
            "id": "msg_test",
            "type": "message",
            "role": "assistant",
            "model": model,
            "content": [{"type": "text", "text": text} for text in texts],
            "stop_reason": stop_reason,
            "stop_sequence": None,
            "usage": {"input_tokens": 120, "output_tokens": 30},
        }
    )


def claude_definition(definition: str, source_numbers: list[int]) -> Answer:
    return claude_message(
        json.dumps({"definition": definition, "source_numbers": source_numbers}),
    )


def claude_error(status: int, message: str, error_code: str | None = None) -> Answer:
    error: dict[str, Any] = {"type": "api_error", "message": message}
    if error_code is not None:
        error["details"] = {"error_code": error_code}
    return json_answer({"type": "error", "error": error, "request_id": "req_test"}, status)


class LocalServer:
    def __init__(self, respond: Respond | Answer) -> None:
        self.requests: list[Received] = []
        # Set when the caller hung up before a slow answer was complete.
        self.client_left = threading.Event()
        self._closing = threading.Event()
        server = self

        class Handler(BaseHTTPRequestHandler):
            timeout = 5

            def do_POST(self) -> None:
                server._handle(self, respond)

            do_GET = do_POST

            def log_message(self, format: str, *args: object) -> None:
                pass

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        # So that closing waits for the handlers.
        self._server.daemon_threads = False
        self.url = f"http://127.0.0.1:{self._server.server_address[1]}"
        self._thread = threading.Thread(target=self._server.serve_forever, args=(0.01,))
        self._thread.start()

    def _handle(self, handler: BaseHTTPRequestHandler, respond: Respond | Answer) -> None:
        received = Received(
            method=handler.command,
            path=handler.path,
            headers={name.lower(): value for name, value in handler.headers.items()},
            body=handler.rfile.read(int(handler.headers.get("Content-Length", 0))),
        )
        self.requests.append(received)
        answer = respond if isinstance(respond, Answer) else respond(received)
        if answer.drop or self._closing.wait(answer.delay):
            return
        try:
            handler.send_response(answer.status)
            handler.send_header("Content-Type", answer.content_type)
            handler.send_header("Content-Length", str(len(answer.body)))
            for name, value in answer.headers.items():
                handler.send_header(name, value)
            handler.end_headers()
            if not answer.byte_every:
                handler.wfile.write(answer.body)
                return
            for byte in answer.body:
                if self._closing.wait(answer.byte_every):
                    return
                handler.wfile.write(bytes([byte]))
                handler.wfile.flush()
        except OSError:
            self.client_left.set()

    def close(self) -> None:
        self._closing.set()
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(5)


Serve = Callable[[Respond | Answer], LocalServer]


@contextmanager
def serving(monkeypatch: pytest.MonkeyPatch) -> Iterator[Serve]:
    """Start local servers, and close all of them at the end."""
    # A proxy of the developer's machine must not receive these requests.
    for name in list(os.environ):
        if name.lower().endswith("_proxy"):
            monkeypatch.delenv(name)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    servers: list[LocalServer] = []

    def start(respond: Respond | Answer) -> LocalServer:
        servers.append(LocalServer(respond))
        return servers[-1]

    try:
        yield start
    finally:
        for server in servers:
            server.close()


def assert_hides(error: BaseException, *secrets: str) -> None:
    """No secret is in the error's text, repr or traceback, and no other error is chained."""
    assert error.__cause__ is None
    assert error.__context__ is None
    shown = "".join(
        [str(error), repr(error), repr(vars(error)), *traceback.format_exception(error)]
    )
    for secret in secrets:
        assert secret not in shown
