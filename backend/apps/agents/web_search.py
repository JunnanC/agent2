"""Bounded, read-only public search with an independent RSS fallback."""

import base64
import json
import logging
import re
import time
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit

import httpx
from django.conf import settings

from .ports import RetrievalCandidate

MAX_RESPONSE_BYTES = 512 * 1024
API_URL = "https://qianfan.baidubce.com/v2/ai_search/web_search"
BING_URL = "https://www.bing.com/search"
logger = logging.getLogger(__name__)


class SearchUnavailable(RuntimeError):
    def __init__(self, provider: str, code: str) -> None:
        self.provider, self.code = provider, code
        super().__init__(code)


class SearchResults(list[RetrievalCandidate]):
    """Keep provider information even when a successful search has no matches."""

    def __init__(self, rows: list[RetrievalCandidate], *, provider: str) -> None:
        super().__init__(rows)
        self.provider = provider


def _failure(provider: str, exc: Exception) -> SearchUnavailable:
    if isinstance(exc, httpx.TimeoutException):
        return SearchUnavailable(provider, "TIMEOUT")
    if isinstance(exc, httpx.HTTPStatusError):
        return SearchUnavailable(provider, f"HTTP_{exc.response.status_code}")
    if isinstance(exc, httpx.HTTPError):
        return SearchUnavailable(provider, "NETWORK_ERROR")
    return SearchUnavailable(provider, "INVALID_RESPONSE")


def search_url(query: str, provider: str = "BAIDU") -> str:
    if provider == "BING":
        return BING_URL + "?" + urlencode({"q": query.strip()[:200]})
    return "https://www.baidu.com/s?" + urlencode({"wd": query.strip()[:200]})


def _public_link(value: str) -> bool:
    try:
        parsed = urlsplit(value)
        return bool(
            parsed.scheme in {"http", "https"} and parsed.hostname
            and not parsed.username and not parsed.password and len(value) <= 2000
        )
    except ValueError:
        return False


def _bing_link(value: str) -> str:
    """Decode Bing's public result redirect, keeping the actual source URL."""
    try:
        parsed = urlsplit(urljoin(BING_URL, value))
        if parsed.hostname in {"www.bing.com", "bing.com"} and parsed.path == "/ck/a":
            encoded = parse_qs(parsed.query).get("u", [""])[0]
            if not encoded.startswith("a1"):
                return ""
            encoded = encoded[2:]
            value = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)).decode("utf-8")
        return value if _public_link(value) else ""
    except (ValueError, UnicodeError):
        return ""


class _BingResults(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.results: list[RetrievalCandidate] = []
        self.depth = 0
        self.container = 0
        self.heading = False
        self.paragraph = False
        self.skip = 0
        self.title: list[str] = []
        self.text: list[str] = []
        self.url = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag == "li":
            self.depth += 1
            if not self.container and "b_algo" in (attributes.get("class") or "").split():
                self.container = self.depth
                self.title, self.text, self.url = [], [], ""
        if tag in {"script", "style"}:
            self.skip += 1
        if self.container and not self.skip:
            if tag == "h2":
                self.heading = True
            if tag == "p":
                self.paragraph = True
            if tag == "a" and self.heading and not self.url:
                self.url = _bing_link(attributes.get("href") or "")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style"}:
            self.skip = max(0, self.skip - 1)
        if tag == "h2":
            self.heading = False
        if tag == "p":
            self.paragraph = False
        if tag == "li":
            if self.container == self.depth:
                title = re.sub(r"\s+", " ", "".join(self.title)).strip()
                snippet = re.sub(r"\s+", " ", " ".join(self.text)).strip()
                if title and snippet and self.url:
                    self.results.append(RetrievalCandidate(
                        source_version_id=f"web:bing:{len(self.results) + 1}",
                        title=title[:180], snippet=snippet[:1200], score=0, url=self.url,
                    ))
                self.container = 0
                self.heading = self.paragraph = False
            self.depth = max(0, self.depth - 1)

    def handle_data(self, data: str) -> None:
        if self.container and not self.skip:
            if self.heading:
                self.title.append(data)
            if self.paragraph:
                self.text.append(data)


def _bing_html(content: bytes, count: int) -> SearchResults:
    html = content.decode("utf-8", errors="replace")
    if any(marker in html.lower() for marker in (
        "captcha", "challenge-form", "verify you are human", "验证你是真人", "验证您是真人",
    )):
        raise SearchUnavailable("BING", "VERIFICATION_REQUIRED")
    parser = _BingResults()
    parser.feed(html)
    rows = []
    seen: set[str] = set()
    for row in parser.results:
        if row.url not in seen:
            seen.add(row.url)
            rows.append(row)
    if not rows and not any(marker in html for marker in (
        'class="b_no"', "There are no results for", "找不到与此相关的结果", "没有与此相关的结果",
    )):
        raise SearchUnavailable("BING", "UNRECOGNIZED_SEARCH_PAGE")
    return SearchResults(rows[:count], provider="BING")


def bing_search(query: str, *, limit: int = 5) -> list[RetrievalCandidate]:
    """Read public RSS or HTML results; never follow result links in this adapter."""
    count = max(0, min(limit, 5))
    if not query.strip() or not count:
        return []
    try:
        started = time.monotonic()
        with httpx.stream(
            "GET", BING_URL, params={"q": query.strip()[:200], "format": "rss"},
            timeout=5, follow_redirects=False,
            headers={"Accept": "application/rss+xml, application/xml, text/xml, text/html",
                     "User-Agent": "Mozilla/5.0"},
        ) as response:
            response.raise_for_status()
            content_type = response.headers.get("content-type", "").lower()
            if not any(kind in content_type for kind in (
                "application/rss+xml", "application/xml", "text/xml", "text/html",
            )):
                raise SearchUnavailable("BING", "UNEXPECTED_CONTENT_TYPE")
            content = bytearray()
            for chunk in response.iter_bytes():
                content.extend(chunk)
                if len(content) > MAX_RESPONSE_BYTES:
                    raise SearchUnavailable("BING", "RESPONSE_TOO_LARGE")
                if time.monotonic() - started > 6:
                    raise SearchUnavailable("BING", "TIMEOUT")
        if "text/html" in content_type:
            return _bing_html(content, count)
        # Search feeds have no DTD; do not process externally supplied entities.
        if b"<!DOCTYPE" in content.upper() or b"<!ENTITY" in content.upper():
            raise SearchUnavailable("BING", "INVALID_RESPONSE")
        root = ET.fromstring(content)
        if root.tag != "rss" or root.find("channel") is None:
            raise SearchUnavailable("BING", "INVALID_RESPONSE")
        results = []
        seen: set[str] = set()
        for item in root.findall("./channel/item"):
            url = (item.findtext("link") or "").strip()
            title = (item.findtext("title") or "").strip()
            snippet = (item.findtext("description") or "").strip()
            if not title or not snippet or not _public_link(url) or url in seen:
                continue
            seen.add(url)
            results.append(RetrievalCandidate(
                source_version_id=f"web:bing:{len(results) + 1}", title=title[:180],
                snippet=snippet[:1200], score=0, url=url,
            ))
            if len(results) >= count:
                break
        return SearchResults(results, provider="BING")
    except (httpx.HTTPError, ValueError, TypeError, AttributeError, ET.ParseError) as exc:
        raise _failure("BING", exc) from exc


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


def _baidu_search(query: str, *, limit: int = 5) -> list[RetrievalCandidate]:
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
                raise SearchUnavailable("BAIDU", "UNEXPECTED_CONTENT_TYPE")
            content = bytearray()
            for chunk in response.iter_bytes():
                content.extend(chunk)
                if len(content) > MAX_RESPONSE_BYTES:
                    raise SearchUnavailable("BAIDU", "RESPONSE_TOO_LARGE")
                if time.monotonic() - started > 6:
                    raise SearchUnavailable("BAIDU", "TIMEOUT")
        if official:
            data = json.loads(content)
            if not isinstance(data, dict):
                raise SearchUnavailable("BAIDU", "INVALID_RESPONSE")
            if data.get("error") or data.get("error_code"):
                raise SearchUnavailable("BAIDU", "PROVIDER_ERROR")
            references = data.get("references")
            if not isinstance(references, list) or any(
                not isinstance(item, dict) for item in references
            ):
                raise SearchUnavailable("BAIDU", "INVALID_RESPONSE")
            results: list[RetrievalCandidate] = []
            for item in references[:max(0, min(limit, 5))]:
                url = item.get("url") or ""
                title = item.get("title") or ""
                snippet = item.get("snippet") or item.get("content") or ""
                if title and snippet and _public_link(url):
                    results.append(RetrievalCandidate(
                        source_version_id=f"web:baidu:{len(results) + 1}",
                        title=title[:180], snippet=snippet[:1200], score=0, url=url[:2000],
                    ))
            if references and not results:
                raise SearchUnavailable("BAIDU", "INVALID_RESPONSE")
            return SearchResults(results, provider="BAIDU")
        parser = _Results()
        html = content.decode("utf-8", errors="replace")
        if any(marker in html for marker in ("百度安全验证", "请输入验证码", "ds_svcp.html")):
            raise SearchUnavailable("BAIDU", "VERIFICATION_REQUIRED")
        parser.feed(html)
        if not parser.results and not any(marker in html for marker in (
            'class="content_none"', 'id="content_none"', "抱歉，没有找到", "没有找到相关结果",
        )):
            raise SearchUnavailable("BAIDU", "UNRECOGNIZED_SEARCH_PAGE")
        return SearchResults(parser.results[:max(0, min(limit, 5))], provider="BAIDU")
    except (httpx.HTTPError, ValueError, TypeError, AttributeError) as exc:
        raise _failure("BAIDU", exc) from exc


def baidu_search(query: str, *, limit: int = 5) -> list[RetrievalCandidate]:
    """Keep the existing injection point while falling back from unavailable Baidu results."""
    if not query.strip() or limit <= 0:
        return []
    try:
        primary = _baidu_search(query, limit=limit)
        if primary:
            return primary
    except SearchUnavailable as exc:
        logger.warning("Public search provider %s unavailable", exc.provider, extra={
            "provider": exc.provider, "error_code": exc.code,
        })
    try:
        return bing_search(query, limit=limit)
    except SearchUnavailable as exc:
        logger.warning("Public search fallback %s unavailable", exc.provider, extra={
            "provider": exc.provider, "error_code": exc.code,
        })
        raise
