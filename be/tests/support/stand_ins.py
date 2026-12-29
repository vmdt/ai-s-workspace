"""A search service and a writer that need no network and no key.

Words in the keyword steer them:
- `[no-sources]`: the search finds nothing.
- `[slow]`: the search takes 5 seconds.
- `[html]`: the page title and the definition hold HTML, which must be shown as plain text.
"""

import time
from collections.abc import Callable

from app.worker.search import Page
from app.worker.writer import Draft

SLOW_SECONDS = 5
MODEL = "stand-in"
DEFINITION = (
    "Đây là định nghĩa mẫu, dùng khi kiểm thử. Nội dung này không đến từ một dịch vụ AI thật."
)
HTML = "<b>in đậm</b><script>document.title = 'changed'</script>"


class StandInSearch:
    def __init__(self, sleep: Callable[[float], object] = time.sleep) -> None:
        self._sleep = sleep

    def search(self, query: str) -> list[Page]:
        if "[slow]" in query:
            self._sleep(SLOW_SECONDS)
        if "[no-sources]" in query:
            return []
        first_title = f"Trang thứ nhất {HTML}" if "[html]" in query else "Trang thứ nhất"
        return [
            Page(title=first_title, url="https://one.example.test/page", text="Nội dung một."),
            Page(title="Trang thứ hai", url="https://two.example.test/page", text="Nội dung hai."),
        ]


class StandInWriter:
    def write(self, keyword: str, pages: list[Page]) -> Draft:
        return Draft(
            definition=f"{DEFINITION} {HTML}" if "[html]" in keyword else DEFINITION,
            source_numbers=list(range(1, len(pages) + 1)),
            model=MODEL,
            input_tokens=100,
            output_tokens=50,
        )
