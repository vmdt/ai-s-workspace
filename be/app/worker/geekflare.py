"""Search with Geekflare: https://docs.geekflare.com/endpoint/search.md"""

import json
import re
import time
from html.parser import HTMLParser
from typing import Any

import httpx2

from app.worker.search import (
    Page,
    SearchBlocked,
    SearchRejected,
    SearchUnavailable,
    ServiceError,
    call_within,
)

BASE_URL = "https://api.geekflare.com"
TIMEOUT_SECONDS = 20.0
MAX_ANSWER_BYTES = 5 * 1024 * 1024
MAX_TEXT_LENGTH = 8_000

_BLOCKED = frozenset({401, 402, 403})
_MAY_PASS = frozenset({408, 422, 424, 429})

_BLOCK_TAGS = (
    "address|article|aside|blockquote|body|dd|div|dl|dt|figcaption|figure|footer|form|h[1-6]|head"
    "|header|html|li|main|nav|ol|p|pre|section|table|tbody|td|th|thead|title|tr|ul"
)
_IS_BLOCK_TAG = re.compile(_BLOCK_TAGS)
_STARTS_AS_HTML = re.compile(r"\s*<(?:!doctype|!--|[a-z][a-z0-9]*[\s/>])", re.IGNORECASE)
_CLOSES_A_BLOCK = re.compile(rf"</(?:{_BLOCK_TAGS})\s*>", re.IGNORECASE)
_MARKDOWN_CODE = re.compile(r"```.*?```|`[^`\n]*`", re.DOTALL)


class GeekflareSearch:
    def __init__(
        self, api_key: str, base_url: str = BASE_URL, timeout: float = TIMEOUT_SECONDS
    ) -> None:
        self._api_key = api_key
        self._url = f"{base_url}/search"
        self._timeout = timeout

    def search(self, query: str) -> list[Page]:
        try:
            status, body = call_within(self._timeout, lambda: self._request(query))
        except (httpx2.HTTPError, httpx2.StreamError, TimeoutError) as error:
            cause = type(error).__name__
        else:
            if 200 <= status < 300:
                return _read_pages(body)
            raise _error_for(status)
        # Raised outside the except block, so that no error with the request in it is chained.
        raise SearchUnavailable(cause)

    def _request(self, query: str) -> tuple[int, bytes]:
        """Return the status and, for a success, the body. Stops at the time and size limits."""
        deadline = time.monotonic() + self._timeout
        body = bytearray()
        with (
            httpx2.Client(timeout=self._timeout, follow_redirects=False) as client,
            client.stream(
                "POST",
                self._url,
                headers={"x-api-key": self._api_key},
                json={
                    "query": query,
                    "location": "vn",
                    "limit": 5,
                    "scrape": True,
                    "scrapeLimit": 3,
                },
            ) as response,
        ):
            if response.is_success:
                for chunk in response.iter_bytes():
                    body += chunk
                    if time.monotonic() > deadline:
                        raise TimeoutError
                    if len(body) > MAX_ANSWER_BYTES:
                        raise httpx2.StreamError("The answer is too large.")
            return response.status_code, bytes(body)


def _error_for(status: int) -> ServiceError:
    if status in _BLOCKED:
        return SearchBlocked(status)
    if 400 <= status < 500 and status not in _MAY_PASS:
        return SearchRejected(status)
    return SearchUnavailable(status)


def _read_pages(body: bytes) -> list[Page]:
    try:
        answer = json.loads(body)
    except ValueError, RecursionError:
        # The error holds the whole answer. Leaving the block first keeps it out of the chain.
        answer = None
    results = answer.get("data") if isinstance(answer, dict) else None
    if not isinstance(results, list):
        raise SearchUnavailable("UnreadableAnswer")
    pages = [
        Page(title=_text(result, "title"), url=url, text=_page_text(result))
        for result in results
        if isinstance(result, dict) and (url := _text(result, "url"))
    ]
    if results and not pages:
        raise SearchUnavailable("UnreadableAnswer")
    return pages


def _text(result: dict[str, Any], name: str) -> str:
    value = result.get(name)
    return value if isinstance(value, str) else ""


def _page_text(result: dict[str, Any]) -> str:
    """Return the page's content, or its snippet when there is no content."""
    return _plain_text(_text(result, "content")) or _plain_text(_text(result, "snippet"))


def _plain_text(content: str) -> str:
    """Turn HTML into text. Markdown stays as it is, also when its code samples show HTML."""
    if _STARTS_AS_HTML.match(content) or _CLOSES_A_BLOCK.search(_MARKDOWN_CODE.sub("", content)):
        parser = _TextOnly()
        try:
            parser.feed(content)
            parser.close()
        except ValueError, AssertionError:
            # Some broken markup is too much for the parser. It then counts as having no text.
            return ""
        content = parser.text()
    return content.strip()[:MAX_TEXT_LENGTH]


class _TextOnly(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._parts: list[str] = []
        self._hidden = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("script", "style"):
            self._hidden = True
        self._break_line(tag)

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style"):
            self._hidden = False
        self._break_line(tag)

    def handle_data(self, data: str) -> None:
        if not self._hidden:
            self._parts.append(data)

    def _break_line(self, tag: str) -> None:
        if tag == "br" or _IS_BLOCK_TAG.fullmatch(tag):
            self._parts.append("\n")

    def text(self) -> str:
        lines = (" ".join(line.split()) for line in "".join(self._parts).splitlines())
        return "\n".join(line for line in lines if line)
