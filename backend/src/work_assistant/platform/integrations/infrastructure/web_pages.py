"""``WebPages``: public web pages for agent context (S3.4b). No JavaScript, no sign-in: the
page as the server sends it, turned into plain text (headings and lists as markdown)."""

import re
from html.parser import HTMLParser

import httpx2

from work_assistant.platform.integrations.application.ports import WebPage
from work_assistant.shared_kernel.domain.errors import InvalidValue

MAX_BYTES = 5_000_000
TIMEOUT_S = 15.0
_SKIP = frozenset(
    {"script", "style", "noscript", "nav", "footer", "header", "svg", "form", "template"}
)
_BLOCKS = frozenset(
    {"p", "div", "section", "article", "main", "br", "tr", "table", "pre", "blockquote", "hr"}
)
_HEADINGS = {"h1": "# ", "h2": "## ", "h3": "### ", "h4": "#### ", "h5": "##### ", "h6": "###### "}


class _Text(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.title: str | None = None
        self._skip = 0
        self._in_title = False
        self._pre = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _SKIP:
            self._skip += 1
        elif tag == "title":
            self._in_title = True
        elif tag in _HEADINGS:
            self.parts.append("\n\n" + _HEADINGS[tag])
        elif tag == "li":
            self.parts.append("\n- ")
        elif tag in ("td", "th"):
            self.parts.append(" | ")
        elif tag == "pre":
            self._pre += 1
            self.parts.append("\n```\n")
        elif tag in _BLOCKS:
            self.parts.append("\n\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in _SKIP:
            self._skip = max(0, self._skip - 1)
        elif tag == "title":
            self._in_title = False
        elif tag == "pre":
            self._pre = max(0, self._pre - 1)
            self.parts.append("\n```\n")
        elif tag in _HEADINGS or tag in _BLOCKS:
            self.parts.append("\n\n")

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title = (self.title or "") + data
        elif not self._skip:
            self.parts.append(data if self._pre else re.sub(r"\s+", " ", data))


def html_to_text(html: str) -> tuple[str | None, str]:
    """``(title, text)``: scripts, styles and navigation dropped; headings, list items,
    table cells and code blocks kept readable."""
    parser = _Text()
    parser.feed(html)
    parser.close()
    text = "".join(parser.parts)
    lines = [line.rstrip() for line in text.splitlines()]
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    title = " ".join((parser.title or "").split()) or None
    return title, text


class HttpWebPages:
    """Implements ``WebPages``."""

    def __init__(self, transport: httpx2.AsyncBaseTransport | None = None) -> None:
        self._transport = transport

    async def fetch(self, url: str) -> WebPage:
        url = url.strip()
        if not url.startswith(("https://", "http://")):
            raise InvalidValue("only http(s) links can be read")
        try:
            async with (
                httpx2.AsyncClient(
                    transport=self._transport,
                    follow_redirects=True,
                    timeout=httpx2.Timeout(TIMEOUT_S),
                    headers={"User-Agent": "WorkAssistant/0.1 (reading a page for an agent)"},
                ) as client,
                client.stream("GET", url) as response,
            ):
                if response.status_code >= 400:
                    raise InvalidValue(f"the page answered {response.status_code}")
                kind = response.headers.get("content-type", "").split(";")[0].strip().lower()
                if not kind.startswith("text/") and kind not in ("application/xhtml+xml", ""):
                    raise InvalidValue(f"it's {kind}, not a page with text")
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body += chunk
                    if len(body) > MAX_BYTES:
                        raise InvalidValue(f"the page is larger than {MAX_BYTES // 1_000_000} MB")
                encoding = response.encoding or "utf-8"
        except httpx2.HTTPError as error:
            raise InvalidValue(f"couldn't reach the page: {type(error).__name__}") from None
        raw = bytes(body).decode(encoding, errors="replace")
        if kind in ("text/html", "application/xhtml+xml", "") and "<" in raw:
            title, text = html_to_text(raw)
        else:
            title, text = None, raw.strip()
        return WebPage(url=url, title=title, text=text, content_type=kind or "text/html")
