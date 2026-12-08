"""Read public web text without forwarding credentials or resolving DNS twice."""

import ipaddress
import re
import socket
import ssl
import time
from dataclasses import dataclass
from html.parser import HTMLParser
from http.client import HTTPConnection
from urllib.parse import urljoin, urlsplit

MAX_PAGE_BYTES = 1024 * 1024
MAX_PAGE_CHARS = 16000


class PageReadError(ValueError):
    pass


@dataclass(frozen=True)
class WebPage:
    url: str
    title: str
    text: str
    links: tuple[tuple[str, str], ...] = ()


def public_address(url: str) -> tuple[str, str, int, str]:
    try:
        parsed = urlsplit(url)
        host = (parsed.hostname or "").encode("idna").decode("ascii")
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        if (
            len(url) > 2000 or parsed.scheme not in {"http", "https"} or not host
            or parsed.username is not None or parsed.password is not None
            or port != (443 if parsed.scheme == "https" else 80)
            or any(ord(char) <= 32 for char in url)
        ):
            raise PageReadError("unsupported_url")
        addresses = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        ips = [str(item[4][0]) for item in addresses]
        if not ips or any(not ipaddress.ip_address(ip).is_global for ip in ips):
            raise PageReadError("non_public_address")
        return parsed.scheme, host, port, ips[0]
    except (OSError, UnicodeError, ValueError) as exc:
        if isinstance(exc, PageReadError):
            raise
        raise PageReadError("invalid_address") from exc


class _PublicConnection(HTTPConnection):
    def __init__(self, host: str, port: int, address: str, secure: bool, timeout: float):
        super().__init__(host, port, timeout=timeout)
        self.address = address
        self.secure = secure

    def connect(self) -> None:
        # Host and TLS SNI retain the origin name; only the checked IP is contacted.
        sock = socket.create_connection((self.address, self.port), self.timeout)
        try:
            self.sock = ssl.create_default_context().wrap_socket(sock, server_hostname=self.host) \
                if self.secure else sock
        except Exception:
            sock.close()
            raise


class _Document(HTMLParser):
    dropped = {"script", "style", "noscript", "nav", "header", "footer", "svg", "form"}
    void = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta",
            "param", "source", "track", "wbr"}
    blocks = {"p", "div", "li", "pre", "h1", "h2", "h3", "h4", "tr", "section", "br"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack: list[tuple[str, bool]] = []
        self.text: list[str] = []
        self.main: list[str] = []
        self.title: list[str] = []
        self.links: list[tuple[str, str]] = []
        self._anchor_href = ""
        self._anchor_text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        hidden = tag in self.dropped or "hidden" in attributes or \
            attributes.get("aria-hidden") == "true"
        hidden = hidden or bool(self.stack and self.stack[-1][1])
        if tag == "a" and not any(item[0] in {"script", "style", "noscript"}
                                  for item in self.stack):
            self._anchor_href = attributes.get("href") or ""
            self._anchor_text = []
        if tag not in self.void:
            self.stack.append((tag, hidden))
        if not hidden and tag in self.blocks:
            self.text.append("\n")
            self.main.append("\n")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        if tag not in self.void:
            self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._anchor_href:
            text = re.sub(r"\s+", " ", "".join(self._anchor_text)).strip()
            if text:
                self.links.append((self._anchor_href, text[:180]))
            self._anchor_href = ""
            self._anchor_text = []
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index][0] == tag:
                del self.stack[index:]
                break
        if tag in self.blocks:
            self.text.append("\n")
            self.main.append("\n")

    def handle_data(self, data: str) -> None:
        if self._anchor_href:
            self._anchor_text.append(data)
        if self.stack and self.stack[-1][1]:
            return
        if any(tag == "title" for tag, _ in self.stack):
            self.title.append(data)
            return
        self.text.append(data)
        if any(tag in {"main", "article"} for tag, _ in self.stack):
            self.main.append(data)

    def content(self) -> str:
        main = "".join(self.main).strip()
        text = main if len(main) >= 80 else "".join(self.text)
        return re.sub(r"\n{3,}", "\n\n", re.sub(r"[^\S\n]+", " ", text)).strip()


def read_web_page(url: str) -> WebPage:
    """Read HTML/plain text, validating and pinning every redirect destination."""
    deadline = time.monotonic() + 12
    for _hop in range(4):
        scheme, host, port, address = public_address(url)
        timeout = min(5.0, deadline - time.monotonic())
        if timeout <= 0:
            raise PageReadError("read_timeout")
        connection = _PublicConnection(host, port, address, scheme == "https", timeout)
        try:
            parsed = urlsplit(url)
            path = (parsed.path or "/") + (f"?{parsed.query}" if parsed.query else "")
            connection.request("GET", path, headers={
                "Accept": "text/html,text/plain,application/xhtml+xml",
                "Accept-Encoding": "identity", "User-Agent": "CourseAssistant/1.0",
            })
            response = connection.getresponse()
            if response.status in {301, 302, 303, 307, 308}:
                location = response.getheader("Location")
                if not isinstance(location, str) or not location:
                    raise PageReadError("invalid_redirect")
                url = urljoin(url, location)
                continue
            if response.status != 200:
                raise PageReadError(f"http_{response.status}")
            content_type = response.getheader("Content-Type", "")
            if content_type.split(";", 1)[0].strip().lower() not in {
                "text/html", "application/xhtml+xml", "text/plain",
            } or response.getheader("Content-Encoding", "identity").lower() != "identity":
                raise PageReadError("unsupported_content")
            body = bytearray()
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise PageReadError("read_timeout")
                if connection.sock:
                    connection.sock.settimeout(min(5, remaining))
                chunk = response.read1(16384)
                if not chunk:
                    break
                body.extend(chunk)
                if len(body) > MAX_PAGE_BYTES:
                    raise PageReadError("page_too_large")
            encoding = re.search(r"charset=[\"']?([\w-]+)", content_type, re.I)
            text = body.decode(encoding[1] if encoding else "utf-8", errors="replace")
            parser = _Document()
            if "html" in content_type.lower():
                parser.feed(text)
                text = parser.content()
            if len(text.strip()) < 40:
                raise PageReadError("no_readable_content")
            return WebPage(url=url, title="".join(parser.title).strip()[:180],
                           text=text.strip()[:MAX_PAGE_CHARS],
                           links=tuple(parser.links[:200]))
        except TimeoutError as exc:
            raise PageReadError("read_timeout") from exc
        except (OSError, LookupError) as exc:
            raise PageReadError("page_unavailable") from exc
        finally:
            connection.close()
    raise PageReadError("too_many_redirects")
