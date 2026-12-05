"""A bounded, read-only Baidu search fallback. Never fetches result links."""

import json
import re
import time
from html.parser import HTMLParser
from urllib.parse import urlencode, urlsplit

import httpx
from django.conf import settings

from .ports import RetrievalCandidate

MAX_RESPONSE_BYTES = 512 * 1024
API_URL = "https://qianfan.baidubce.com/v2/ai_search/web_search"


def search_url(query: str) -> str:
    return "https://www.baidu.com/s?" + urlencode({"wd": query.strip()[:200]})


class _Results(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.results: list[RetrievalCandidate] = []
        self.depth = 0
        self.container = 0
        self.heading = False
        self.skip = 0
        self.text: list[str] = []
        self.title: list[str] = []
        self.url = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag == "div":
            self.depth += 1
            classes = (attributes.get("class") or "").split()
            if not self.container and {"result", "c-container"}.intersection(classes):
                self.container = self.depth
                self.text, self.title, self.url = [], [], ""
        if tag in {"script", "style"}:
            self.skip += 1
        if self.container and not self.skip:
            if tag == "h3":
                self.heading = True
            if tag == "a" and self.heading and not self.url:
                href = attributes.get("href") or ""
                if urlsplit(href).scheme in {"https", "http"}:
                    self.url = href[:2000]

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style"}:
            self.skip = max(0, self.skip - 1)
        if tag == "h3":
            self.heading = False
        if tag == "div":
            if self.container == self.depth:
                title = re.sub(r"\s+", " ", "".join(self.title)).strip()
                snippet = re.sub(r"\s+", " ", " ".join(self.text)).strip()
                if title and self.url and len(snippet) > 20:
                    self.results.append(RetrievalCandidate(
                        source_version_id=f"web:baidu:{len(self.results) + 1}",
                        title=title[:180], snippet=snippet[:1200], score=0,
                        url=self.url,
                    ))
                self.container, self.heading = 0, False
            self.depth = max(0, self.depth - 1)

    def handle_data(self, data: str) -> None:
        if self.container and not self.skip:
            self.text.append(data)
            if self.heading:
                self.title.append(data)


def baidu_search(query: str, *, limit: int = 5) -> list[RetrievalCandidate]:
    if not query.strip():
        return []
    try:
        api_key = settings.BAIDU_SEARCH_API_KEY
        official = bool(api_key)
        payload = {"messages": [{"role": "user", "content": query.strip()[:200]}],
                   "search_source": "baidu_search_v2",
                   "resource_type_filter": [{"type": "web", "top_k": max(1, min(limit, 5))}]}
        started = time.monotonic()
        with httpx.stream(
            "POST" if official else "GET", API_URL if official else search_url(query),
            json=payload if official else None, timeout=5, follow_redirects=False,
            headers={"Authorization": f"Bearer {api_key}", "Accept": "application/json"}
            if official else {"User-Agent": "Mozilla/5.0", "Accept": "text/html"},
        ) as response:
            response.raise_for_status()
            expected_type = "application/json" if official else "text/html"
            if expected_type not in response.headers.get("content-type", ""):
                return []
            content = bytearray()
            for chunk in response.iter_bytes():
                content.extend(chunk)
                if len(content) > MAX_RESPONSE_BYTES or time.monotonic() - started > 6:
                    return []
        if official:
            data = json.loads(content)
            results: list[RetrievalCandidate] = []
            for item in data.get("references", [])[:max(0, min(limit, 5))]:
                url = item.get("url") or ""
                title = item.get("title") or ""
                snippet = item.get("snippet") or item.get("content") or ""
                if title and snippet and urlsplit(url).scheme in {"https", "http"}:
                    results.append(RetrievalCandidate(
                        source_version_id=f"web:baidu:{len(results) + 1}",
                        title=title[:180], snippet=snippet[:1200], score=0, url=url[:2000],
                    ))
            return results
        parser = _Results()
        parser.feed(content.decode("utf-8", errors="replace"))
        return parser.results[:max(0, min(limit, 5))]
    except (httpx.HTTPError, ValueError, TypeError, AttributeError):
        return []
