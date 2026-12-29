import json
import time
from collections.abc import Iterator

import pytest

from app.worker import geekflare
from app.worker.geekflare import GeekflareSearch
from app.worker.search import (
    Page,
    SearchBlocked,
    SearchRejected,
    SearchUnavailable,
    ServiceError,
)
from tests.support.services import (
    Answer,
    LocalServer,
    Serve,
    assert_hides,
    search_answer,
    serving,
)

KEY = "search-key-1f9c2e7b"
QUERY = "khái niệm bí mật"
URL = "https://example.test/page"


@pytest.fixture
def serve(monkeypatch: pytest.MonkeyPatch) -> Iterator[Serve]:
    with serving(monkeypatch) as start:
        yield start


def adapter(server: LocalServer, timeout: float = 5) -> GeekflareSearch:
    return GeekflareSearch(KEY, base_url=server.url, timeout=timeout)


def failure(search: GeekflareSearch) -> ServiceError:
    with pytest.raises(ServiceError) as raised:
        search.search(QUERY)
    assert_hides(raised.value, KEY, QUERY)
    return raised.value


def only_text(serve: Serve, **fields: object) -> str:
    server = serve(search_answer({"title": "A page", "url": URL, **fields}))
    [page] = adapter(server).search(QUERY)
    return page.text


def test_the_request(serve: Serve) -> None:
    server = serve(search_answer())

    adapter(server).search(QUERY)

    [request] = server.requests
    assert (request.method, request.path) == ("POST", "/search")
    assert request.headers["x-api-key"] == KEY
    assert request.headers["content-type"] == "application/json"
    assert request.json() == {
        "query": QUERY,
        "location": "vn",
        "limit": 5,
        "scrape": True,
        "scrapeLimit": 3,
    }


def test_the_service_and_its_time_limit() -> None:
    assert geekflare.BASE_URL == "https://api.geekflare.com"
    assert geekflare.TIMEOUT_SECONDS == 20


@pytest.mark.parametrize(
    "content",
    [{}, {"content": ""}, {"content": None}, {"content": "<script>only()</script>"}],
    ids=["missing", "empty", "null", "only a script"],
)
def test_the_snippet_stands_in_for_missing_content(
    serve: Serve, content: dict[str, object]
) -> None:
    assert only_text(serve, snippet="The snippet.", **content) == "The snippet."


@pytest.mark.parametrize(
    ("content", "text"),
    [
        (
            "<!DOCTYPE html><html><head><title>T</title><style>p {color: red}</style>"
            "<script>alert('script')</script></head><body><h1>Heading</h1>"
            "<p>First   <b>bold</b> line<br>Second &amp; last</p>"
            "<ul><li>One</li><li>Two</li></ul></body></html>",
            "T\nHeading\nFirst bold line\nSecond & last\nOne\nTwo",
        ),
        (
            "Words first <script>x()</script><p>then a paragraph</p>",
            "Words first\nthen a paragraph",
        ),
    ],
    ids=["a document", "a fragment"],
)
def test_html_becomes_text_without_scripts(serve: Serve, content: str, text: str) -> None:
    assert only_text(serve, content=content) == text


@pytest.mark.parametrize(
    "content",
    [
        "# Heading\n\nSome *text* with a < b and [a link](https://example.test).",
        "Use this:\n\n```html\n<div><p>Kept</p></div>\n```\n\nThe end.",
        "Close a paragraph with `</p>` and that is all.",
    ],
    ids=["plain", "a code block with HTML", "inline code with a tag"],
)
def test_markdown_stays_as_it_is(serve: Serve, content: str) -> None:
    assert only_text(serve, content=content) == content


@pytest.mark.parametrize("field", ["content", "snippet"])
def test_a_text_is_cut_to_8000_characters(serve: Serve, field: str) -> None:
    assert only_text(serve, **{field: "a" * 8_000 + "b"}) == "a" * 8_000


def test_results_without_an_address_are_skipped(serve: Serve) -> None:
    server = serve(
        search_answer(
            {"title": "No address", "content": "x"},
            "not a result",
            {"url": URL, "content": "Kept."},
        )
    )

    assert adapter(server).search(QUERY) == [Page("", URL, "Kept.")]


@pytest.mark.parametrize(
    ("status", "error"),
    [
        *((status, SearchBlocked) for status in (401, 402, 403)),
        *((status, SearchUnavailable) for status in (408, 422, 424, 429, 500, 503)),
        *((status, SearchRejected) for status in (400, 404, 413)),
    ],
)
def test_what_a_status_means(serve: Serve, status: int, error: type[ServiceError]) -> None:
    server = serve(Answer(status, json.dumps({"message": f"{KEY} {QUERY}"}).encode()))

    raised = failure(adapter(server))

    assert type(raised) is error
    assert raised.cause == status
    assert len(server.requests) == 1


@pytest.mark.parametrize(
    "body",
    [
        f'{{"data": ["{QUERY}"'.encode(),
        b"",
        b"<html>Down for a moment</html>",
        b"\xff\xfe\xfa",
        b"[" * 100_000,
        b"[]",
        b"{}",
        b'{"data": null}',
        b'{"data": {}}',
        b'{"data": [{"title": "No address"}]}',
        b'{"results": []}',
    ],
    ids=[
        "broken JSON",
        "empty",
        "not JSON",
        "not text",
        "nested too deeply",
        "a list",
        "no data",
        "null data",
        "data that is no list",
        "no result with an address",
        "other names",
    ],
)
def test_an_unreadable_answer_may_pass(serve: Serve, body: bytes) -> None:
    raised = failure(adapter(serve(Answer(200, body))))

    assert type(raised) is SearchUnavailable
    assert raised.cause == "UnreadableAnswer"


def test_a_slow_body_ends_at_the_limit(serve: Serve) -> None:
    # A byte every 20 ms: no single read is slow, but the whole body would take 8 seconds.
    server = serve(Answer(body=b" " * 400, byte_every=0.02))
    started = time.monotonic()

    raised = failure(adapter(server, timeout=0.3))

    assert time.monotonic() - started < 1
    assert type(raised) is SearchUnavailable
    assert raised.cause == "TimeoutError"
    # The request itself is given up too, not only the wait for it.
    assert server.client_left.wait(2)


def test_silence_ends_at_the_limit(serve: Serve) -> None:
    started = time.monotonic()

    raised = failure(adapter(serve(Answer(delay=5)), timeout=0.2))

    assert time.monotonic() - started < 1
    assert type(raised) is SearchUnavailable


def test_a_dropped_connection_may_pass(serve: Serve) -> None:
    raised = failure(adapter(serve(Answer(drop=True))))

    assert type(raised) is SearchUnavailable
    assert raised.cause == "RemoteProtocolError"


def test_a_too_large_answer_is_not_read(serve: Serve, monkeypatch: pytest.MonkeyPatch) -> None:
    assert geekflare.MAX_ANSWER_BYTES == 5 * 1024 * 1024
    monkeypatch.setattr(geekflare, "MAX_ANSWER_BYTES", 100)
    server = serve(search_answer({"url": URL, "content": "a" * 200}))

    raised = failure(adapter(server))

    assert type(raised) is SearchUnavailable
    assert raised.cause == "StreamError"


def test_no_redirect_is_followed(serve: Serve) -> None:
    other = serve(search_answer())
    server = serve(Answer(307, headers={"Location": f"{other.url}/search"}))

    raised = failure(adapter(server))

    assert type(raised) is SearchUnavailable
    # The key never reached the other address.
    assert other.requests == []


def test_html_that_the_parser_cannot_read_counts_as_no_text(serve: Serve) -> None:
    # A character number with more digits than Python turns into an int.
    hostile = "<p>&#" + "1" * 5_000 + ";</p>"
    server = serve(
        search_answer(
            {"title": "With a snippet", "url": URL, "content": hostile, "snippet": "The snippet."},
            {"title": "Without one", "url": URL, "content": hostile},
            {"title": "Good", "url": URL, "content": "<p>Good.</p>"},
        )
    )

    assert adapter(server).search(QUERY) == [
        Page("With a snippet", URL, "The snippet."),
        Page("Without one", URL, ""),
        Page("Good", URL, "Good."),
    ]


def test_an_assertion_of_the_parser_counts_as_no_text(
    serve: Serve, monkeypatch: pytest.MonkeyPatch
) -> None:
    def feed(parser: object, data: str) -> None:
        raise AssertionError("broken markup")

    monkeypatch.setattr(geekflare._TextOnly, "feed", feed)

    assert only_text(serve, content="<p>x</p>", snippet="The snippet.") == "The snippet."
