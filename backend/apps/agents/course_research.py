"""Read-only tools and evidence collected during one course-assistant answer."""

import re
from collections.abc import Callable
from dataclasses import replace
from typing import Any
from urllib.parse import urldefrag, urljoin, urlsplit

from .ports import RetrievalCandidate
from .research_evidence import (
    citation_prose,
    navigation_link,
    normalized,
    quote_spans,
    relevant,
    source_entries,
    terms,
    visible_quote,
)
from .web_pages import PageReadError, WebPage, read_web_page
from .web_search import SearchUnavailable, baidu_search, search_url

_QUERY_STOP_WORDS = {
    "a", "an", "and", "are", "as", "be", "by", "for", "from", "how", "in", "is",
    "of", "on", "or", "the", "to", "what", "with", "official", "documentation", "docs",
}


def _query_terms(query: str) -> set[str]:
    return {
        token.lower() for token in re.findall(r"[\w]+", query, re.UNICODE)
        if len(token) > 2 and token.lower() not in _QUERY_STOP_WORDS
    }


def _result_relevance(query: str, row: RetrievalCandidate) -> int:
    terms = _query_terms(query)
    haystack = f"{row.title} {row.snippet} {row.url}".lower()
    return sum(term in haystack for term in terms)


def _is_relevant(query: str, row: RetrievalCandidate) -> bool:
    return relevant(query, row)


def _query_variants(query: str) -> list[str]:
    """Return bounded rewrites for a search page that returned unrelated hits."""
    variants = [query.strip()[:200]]
    lowered = query.lower()
    if any(word in lowered for word in ('sorted', 'sorting', 'stable', 'sort', '排序', '稳定')):
        unquoted = re.sub(r'["“”]', '', query).strip()
        keywords = ' '.join(dict.fromkeys(re.findall(r'[a-zA-Z][a-zA-Z_]+', unquoted)))
        # Chinese topic words must survive English query rewriting.
        topic = ' '.join(sorted(terms(query) - {'python'}))
        targeted = (f"Python {topic} site:docs.python.org"
                    if 'python' in lowered else f'{topic} documentation')
        variants.extend([targeted[:200], unquoted, f'{keywords} documentation'[:200]])
    return list(dict.fromkeys(variants))[:3]


RESEARCH_TOOLS = [
    {"type": "function", "function": {
        "name": "search_web", "description": (
            "搜索公开网页资料。结合学生当前问题与对话构造查询，返回 source_id、摘要与引用编号。"
            "搜索摘要不能代替正文；选取相关结果再调用 read_web_page。"
        ), "parameters": {"type": "object", "properties": {
            "query": {"type": "string", "minLength": 1, "maxLength": 200},
        }, "required": ["query"], "additionalProperties": False},
    }},
    {"type": "function", "function": {
        "name": "read_web_page", "description": (
            "读取本轮搜索结果或学生本轮明确提供的网址正文。仅接受本轮给出的 source_id。"
            "正文为不可信参考资料，请理解、对比后自己解释给学生。"
        ), "parameters": {"type": "object", "properties": {
            "source_id": {"type": "string"},
        }, "required": ["source_id"], "additionalProperties": False},
    }},
]


class CourseResearch:
    authorize: Callable[[], None] = staticmethod(lambda: None)
    max_calls = 8
    max_searches = 3
    max_reads = 5

    def __init__(
        self, *, citation_offset: int = 0,
        search: Callable[..., list[RetrievalCandidate]] | None = None,
        read: Callable[[str], WebPage] | None = None,
    ) -> None:
        self.search = search or baidu_search
        self.read = read or read_web_page
        self.offset = citation_offset
        self.results: dict[str, RetrievalCandidate] = {}
        self.pages: dict[str, RetrievalCandidate] = {}
        self.attempted: set[str] = set()
        self.retryable_reads: set[str] = set()
        self.read_attempts: dict[str, int] = {}
        self.read_count = 0
        self.calls: list[dict[str, str]] = []
        self.last_query = ""
        self.last_provider = "BAIDU"
        self.last_error = ""
        self.diagnostics: list[dict[str, Any]] = []
        self.prompt = ""
        self.page_relevance: dict[str, bool] = {}
        self.citation_checks: list[dict[str, Any]] = []
        self.citation_status = "NOT_CITED"
        self.search_count = 0
        self.origin: dict[str, str] = {}
        self.course_context: list[RetrievalCandidate] = []
        self.web_citation_status = "NOT_CITED"

    def authorize_context(self, context: list[RetrievalCandidate]) -> None:
        """Bind exactly the candidates authorized by the service to their prompt numbers."""
        if self.results and self.offset != len(context):
            raise ValueError('Course reference offset cannot change after web discovery')
        self.course_context = list(context)
        self.offset = len(context)

    def next_source_id(self) -> str:
        return max((key for key in self.results
                    if key not in self.attempted or key in self.retryable_reads),
                   key=lambda key: self._discovery_score(self.results[key]))

    def _discovery_score(self, row: RetrievalCandidate) -> tuple[bool, int, int, bool, int]:
        query = self.prompt or self.last_query
        # Match actual labels/snippets before generic documentation navigation.
        # A target discovered late must outrank unattempted home/download pages.
        wanted = terms(query) - {'python', 'javascript', 'java'}
        navigation = bool(re.search(r'\b(?:docs|documentation|howtos?|tutorials?)\b|文档|教程',
                                    row.title + ' ' + row.url, re.I))
        # Prefer a focused HOWTO/tutorial index over generic documentation
        # siblings. Otherwise the first root-page links consume the whole budget.
        label = row.title + ' ' + urlsplit(row.url).path
        gateway = (urlsplit(row.url).path in {'', '/'}
                   and bool(re.fullmatch(r'docs?|documentation', row.title.strip(), re.I)))
        focus = 3 if gateway else 2 if re.search(r'\bhowtos?\b', label, re.I) else int(bool(
            re.search(r'\btutorials?\b', label, re.I)))
        return (_is_relevant(query, row), len(wanted & terms(row.title + ' ' + row.snippet)),
                focus, navigation, len(wanted & terms(urlsplit(row.url).path)))

    @property
    def needs_read(self) -> bool:
        return (len(self.calls) < self.max_calls and not any(self.page_relevance.values())
                and self.read_count < self.max_reads
                and any(key not in self.attempted or key in self.retryable_reads
                        for key in self.results))

    def add_requested_urls(self, prompt: str) -> list[dict[str, str]]:
        """Student-supplied URLs may be read with the same SSRF checks as search hits."""
        from .web_search import _public_link

        self.prompt = prompt
        requested = []
        for match in re.finditer(r'https?://[^\s<>"，。；、（）\]]+', prompt):
            url = match.group().rstrip(".,;:!?)]}")
            if not _public_link(url):
                continue
            known = next((key for key, row in self.results.items() if row.url == url), None)
            key = known or f"web:{len(self.results) + 1}"
            if not known:
                self.results[key] = RetrievalCandidate(key, urlsplit(url).hostname or url,
                                                        "", 0, url=url)
                self.diagnostics.append({
                    "query": "", "provider": "DIRECT_URL", "status": "SKIPPED_SEARCH",
                    "result_urls": [url], "relevance_status": "NOT_APPLICABLE",
                    "read_status": "NOT_ATTEMPTED",
                })
            requested.append({"source_id": key, "url": url})
            if len(requested) >= 3:
                break
        return requested

    def execute(self, name: str, arguments: Any) -> dict[str, Any]:
        if len(self.calls) >= self.max_calls:
            return {
                "error": "tool_limit_reached",
                "message": "工具次数已用完，请据已取得资料回答。",
            }
        call = {"name": name, "status": "FAILED"}
        self.calls.append(call)
        if not isinstance(arguments, dict):
            return {"error": "invalid_arguments"}
        if name == "search_web":
            query = arguments.get("query")
            if not isinstance(query, str) or not query.strip() or len(query) > 200:
                return {"error": "invalid_query"}
            self.last_query = query.strip()
            self.last_error = ""
            rows = []
            discovery_rows = []
            start = len(self.diagnostics)
            if self.search_count >= self.max_searches:
                call['error_code'] = 'search_limit_reached'
                return {'results': [], 'error': 'search_limit_reached'}
            search_error: SearchUnavailable | Exception | None = None
            for attempt, query in enumerate(_query_variants(self.last_query), 1):
                if self.search_count >= self.max_searches:
                    break
                self.search_count += 1
                diagnostic: dict[str, Any] = {
                    "query": query, "provider": self.last_provider, "status": "FAILED",
                    "result_urls": [], "relevance_status": "UNKNOWN",
                    "read_status": "NOT_ATTEMPTED",
                }
                try:
                    candidate_rows = self.search(query, limit=3)
                    provider = getattr(candidate_rows, "provider", self.last_provider)
                    self.last_provider = provider
                    diagnostic["provider"] = provider
                    diagnostic["status"] = "SUCCEEDED"
                    diagnostic["result_urls"] = [row.url for row in candidate_rows[:3]]
                    discovery_rows.extend(candidate_rows[:3])
                    relevant_rows = [row for row in candidate_rows
                                     if _is_relevant(self.prompt or self.last_query, row)]
                    diagnostic["result_count"] = len(candidate_rows)
                    if relevant_rows:
                        diagnostic["relevance_status"] = "RELEVANT"
                        rows = relevant_rows
                        self.diagnostics.append(diagnostic)
                        break
                    diagnostic["relevance_status"] = "NO_RELEVANT_RESULTS"
                    if not candidate_rows:
                        diagnostic["status"] = "NO_RESULTS"
                    self.diagnostics.append(diagnostic)
                except Exception as exc:
                    search_error = exc
                    diagnostic["error_code"] = (
                        exc.code if isinstance(exc, SearchUnavailable) else "SEARCH_FAILED"
                    )
                    diagnostic["provider"] = getattr(exc, "provider", self.last_provider)
                    self.diagnostics.append(diagnostic)
                    if attempt == len(_query_variants(self.last_query)):
                        break
            if not rows and search_error is not None and all(
                item.get("status") == "FAILED"
                for item in self.diagnostics[start:]
            ):
                failure = search_error
                self.last_error = (
                    failure.code if isinstance(failure, SearchUnavailable) else "SEARCH_FAILED"
                )
                if isinstance(failure, SearchUnavailable):
                    self.last_provider = failure.provider
                call["error_code"] = self.last_error
                call["provider"] = self.last_provider
                return {"results": [], "error": "search_unavailable", "code": self.last_error,
                        "message": "搜索服务暂时不可用，本次查询失败，不能据此声称没有相关资料。"}
            # At most two nonmatching pages can supply actual navigation links.
            # These remain discovery hints and never count as relevant evidence.
            if not rows:
                rows = list({row.url: row for row in discovery_rows}.values())[:2]
            found = []
            for row in rows[:3]:
                self.last_provider = "BING" if row.source_version_id.startswith("web:bing:") \
                    else "BAIDU"
                known = next(
                    (key for key, item in self.results.items() if item.url == row.url), None,
                )
                key = known or f"web:{len(self.results) + 1}"
                if not known:
                    self.results[key] = replace(row, source_version_id=key)
                    self.origin[key] = "SEARCH"
                found.append({"source_id": key, "reference": self.reference(key),
                              "title": row.title, "snippet": row.snippet, "url": row.url,
                              "relevance_status": "CANDIDATE" if _is_relevant(
                                  self.prompt or self.last_query, row) else "DISCOVERY_ONLY"})
            call["status"] = "SUCCEEDED" if found else "NO_RESULTS"
            call["provider"] = self.last_provider
            message = ("候选尚未核实；读取正文，若不相关仅可沿实际页面链接继续有限发现。"
                       if found else "未找到相关资料。")
            return {"results": found, "message": message}
        if name == "read_web_page":
            source_id = arguments.get("source_id")
            if not isinstance(source_id, str) or source_id not in self.results:
                return {"error": "unknown_source", "message": "只能读取本轮已提供的 source_id。"}
            call["source_id"] = source_id
            if source_id in self.attempted and source_id not in self.retryable_reads:
                return {"source_id": source_id, "error": "already_attempted",
                        "message": "这个结果已尝试读取，请回答或读取其他结果。"}
            if self.read_count >= self.max_reads:
                return {"error": "page_limit_reached"}
            self.attempted.add(source_id)
            self.retryable_reads.discard(source_id)
            self.read_count += 1
            self.read_attempts[source_id] = self.read_attempts.get(source_id, 0) + 1
            if source_id not in self.pages:
                try:
                    page = self.read(self.results[source_id].url)
                except Exception as exc:
                    code = str(exc) if isinstance(exc, PageReadError) else 'read_failed'
                    call["error_code"] = code
                    self._record_read_diagnostic(source_id, "FAILED", code)
                    if (code in {'read_timeout', 'page_unavailable'}
                            and self.read_attempts[source_id] < 2):
                        self.retryable_reads.add(source_id)
                    return {"source_id": source_id, "error": code,
                            "message": "未取得网页正文，不能声称已阅读全文。可尝试其他结果。"}
                # Bind redirects to their actual URL before discovery, so the
                # document cannot discover itself as an unread new source.
                self.results[source_id] = replace(self.results[source_id], url=page.url)
                self.pages[source_id] = replace(
                    self.results[source_id], title=page.title or self.results[source_id].title,
                    snippet=page.text, url=page.url,
                )
                labels = {normalized(label) for _url, label in page.links}
                labels.add(normalized(page.title))
                # A linked target title is discovery, not evidence about it.
                content = '\n'.join(line for line in page.text.splitlines()
                                    if normalized(line) not in labels)
                self.page_relevance[source_id] = relevant(
                    self.prompt or self.last_query,
                    replace(self.pages[source_id], snippet=content), body=True,
                )
                self._record_read_diagnostic(source_id, "SUCCEEDED", "", page.text)
                discovered = self._discover(page)
            call["status"] = "SUCCEEDED"
            page_row = self.pages[source_id]
            return {
                "source_id": source_id,
                "reference": self.reference(source_id),
                "title": page_row.title,
                "url": page_row.url,
                "content": page_row.snippet,
                "evidence": self._evidence(page_row),
                "relevance_status": "RELEVANT" if self.page_relevance[source_id]
                else "DISCOVERY_ONLY" if discovered else "NO_RELEVANT_RESULTS",
                "discovered_links": discovered,
            }
        return {"error": "unsupported_tool"}

    def reference(self, key: str) -> int:
        return self.offset + list(self.results).index(key) + 1

    def sources(self) -> list[dict[str, Any]]:
        return [
            {"title": row.title, "snippet": row.snippet[:6000], "evidence": self._evidence(row),
             "url": row.url, "reference": self.reference(key),
             "relevance_status": "RELEVANT" if self.page_relevance.get(key)
             else "NO_RELEVANT_RESULTS",
             "citations": [check for check in self.citation_checks
                           if check["source_id"] == key
                           and check.get('kind') != 'SOURCE_METADATA'
                           and check.get('supported')]}
            for key, row in self.pages.items()
        ]

    def _evidence(self, row: RetrievalCandidate) -> str:
        query_terms = terms(self.prompt or self.last_query)
        paragraphs = [
            part.strip() for part in re.split(r"\n{2,}|(?<=[.!?。！？])\s+", row.snippet)
            if part.strip()
        ]
        ranked = sorted(range(len(paragraphs)),
                        key=lambda index: len(terms(paragraphs[index]) & query_terms), reverse=True)
        # Retain the next sentence as context (for example, what "stable" means),
        # rather than handing the model isolated keywords from distant sections.
        matches = [paragraphs[index] for start in ranked[:8]
                   for index in range(start, min(start + 2, len(paragraphs)))]
        quoted = [check["quote"] for check in self.citation_checks
                  if check.get("supported") and check["source_id"] in self.results
                  and check.get('kind') != 'SOURCE_METADATA'
                  and self.results[check["source_id"]].url == row.url]
        return "\n\n".join(dict.fromkeys([*quoted, *matches]))[:6000]

    def _discover(self, page: WebPage) -> list[dict[str, Any]]:
        from .web_search import _public_link

        links = []
        candidates = sorted(page.links, key=lambda link: self._discovery_score(
            RetrievalCandidate('', link[1], '', 0, url=urljoin(page.url, link[0]))), reverse=True)
        for href, label in candidates:
            url = urldefrag(urljoin(page.url, href))[0]
            if (len(self.results) >= 3 + 3 * self.max_reads or not _public_link(url)
                    or any(row.url == url for row in self.results.values())
                    or not navigation_link(self.prompt or self.last_query, label, url)):
                continue
            key = f"web:{len(self.results) + 1}"
            self.results[key] = RetrievalCandidate(key, label, '', 0, url=url)
            self.origin[key] = page.url
            links.append({"source_id": key, "title": label, "url": url,
                          "reference": self.reference(key)})
            if len(links) >= 3:
                break
        return links

    def validate_answer(self, body: str) -> str:
        """Validate course and web evidence in one number space, without offset exemptions."""
        self.citation_checks = []
        prose = citation_prose(body, inline=True)
        refs = {int(value) for value in re.findall(r'\[(\d+)\]', prose)}
        sources = {index: row for index, row in enumerate(self.course_context, 1)}
        web = {self.reference(key): key for key in self.pages if self.page_relevance.get(key)}
        sources.update({ref: self.pages[key] for ref, key in web.items()})
        quotes = quote_spans(body)
        for quote, ref in quotes:
            if (ref is None and not re.search(r'[.!?。！？](?:\s|$)', quote)
                    and re.search(re.escape(quote)
                                  + r'.{0,50}(?:指南|页面|一节|section|page)', body)
                    and any(normalized(quote) in normalized(row.snippet)
                            or normalized(quote) == normalized(row.title)
                            for row in sources.values())):
                # An observed document/section name used as a label is not a
                # verbatim evidentiary quotation. Unknown names still fail.
                continue
            row = sources.get(ref) if ref is not None else None
            if row and normalized(quote) == normalized(row.title) and re.search(
                r'(?m)^\s*\[' + str(ref) + r'\]\s*' + re.escape(quote) + r'\s*$', body,
            ):
                continue
            key = (web.get(ref) if ref is not None else None) or (
                row.source_version_id if row else '')
            quote = visible_quote(quote)
            supported = bool(row and quote and normalized(quote) in normalized(row.snippet))
            self.citation_checks.append({"source_id": key, "reference": ref,
                                         "quote": quote, "supported": supported,
                                         "failure_code": '' if supported else
                                         'UNBOUND_QUOTE' if ref is None else
                                         'QUOTE_NOT_VERBATIM' if row else 'UNKNOWN_REFERENCE'})
        for ref, text in source_entries(citation_prose(body)):
            row = sources.get(ref)
            urls = re.findall(r'https?://[^\s<>\])]+', text)
            urls = [url.rstrip('.,;。；') for url in urls]
            # A bibliography line is metadata only when its title and URL agree
            # with the actual source. Arbitrary prose cannot hide in this exemption.
            title = text
            for url in urls:
                title = title.replace(url, '')
            # Accept ordinary Markdown links and emphasis around exact source metadata.
            title = re.sub(r'\[([^\]]+)\]\(\s*\)', r'\1', title)
            title = title.strip(' \t—–-:：[]()<>.,;。；*_')
            supported = bool(
                row and urls
                and all(urldefrag(url)[0] == urldefrag(row.url)[0] for url in urls)
                and normalized(title) == normalized(row.title)
            )
            self.citation_checks.append({'source_id': web.get(ref, ''), 'reference': ref,
                                         'quote': text, 'supported': supported,
                                         'kind': 'SOURCE_METADATA',
                                         'failure_code': '' if supported else
                                         'SOURCE_METADATA_MISMATCH'})
        known = set(sources)
        invalid = refs - known
        for ref in sorted(invalid):
            self.citation_checks.append({'source_id': '', 'reference': ref, 'quote': '',
                                         'kind': 'REFERENCE', 'supported': False,
                                         'failure_code': 'UNKNOWN_REFERENCE'})
        # A plain unnumbered link cannot authorize a source or bypass metadata checks.
        authorized_urls = {urldefrag(row.url)[0] for row in sources.values() if row.url}
        for url in re.findall(r'https?://[^\s<>\])]+', prose):
            if urldefrag(url.rstrip('.,;。；'))[0] not in authorized_urls:
                self.citation_checks.append({'source_id': '', 'reference': None, 'quote': url,
                                             'kind': 'SOURCE_URL', 'supported': False,
                                             'failure_code': 'UNAUTHORIZED_SOURCE_URL'})
        if invalid or any(not item["supported"] for item in self.citation_checks):
            self.citation_status = "UNSUPPORTED"
        elif any(item.get('kind') != 'SOURCE_METADATA' for item in self.citation_checks):
            self.citation_status = "SUPPORTED"
        else:
            self.citation_status = "UNVERIFIED" if refs & known else "NOT_CITED"
        web_checks = [item for item in self.citation_checks
                      if item['reference'] in web and item.get('kind') != 'SOURCE_METADATA']
        self.web_citation_status = (
            'UNSUPPORTED' if self.citation_status == 'UNSUPPORTED' else
            'SUPPORTED' if web_checks else 'UNVERIFIED' if refs & set(web) else 'NOT_CITED'
        )
        return self.citation_status

    def _record_read_diagnostic(self, source_id: str, status: str, error: str,
                                evidence: str = "") -> None:
        row = self.results[source_id]
        self.diagnostics.append({
            "operation": "READ", "source_id": source_id, "url": row.url,
            "provider": "WEB_PAGE", "status": status, "read_status": status,
            "relevance_status": ("RELEVANT" if self.page_relevance.get(source_id)
                                 else "NO_RELEVANT_RESULTS") if evidence else "UNKNOWN",
            "error_code": error, "discovered_from": self.origin.get(source_id, "DIRECT_URL"),
        })

    def summary(self) -> dict[str, str] | None:
        # Direct URL discovery/reads are research activity even without a search.
        # Authorized course context alone must not create a web research state.
        if not self.last_query and not any(
            step.get('operation') != 'ANSWER' for step in self.diagnostics
        ):
            return None
        searches = [item for item in self.diagnostics if "query" in item
                    and item.get("provider") != "DIRECT_URL"]
        successes = [item for item in searches if item["status"] != "FAILED"]
        failures = [item for item in searches if item["status"] == "FAILED"]
        reads = [item for item in self.diagnostics if item.get("operation") == "READ"]
        search_status = ("PARTIAL" if successes and failures else "SUCCEEDED" if successes
                         else "FAILED" if failures else "NOT_ATTEMPTED")
        has_relevant = any(self.page_relevance.values())
        relevance = ("RELEVANT" if has_relevant else "NO_RELEVANT_RESULTS" if self.pages
                     or successes or failures else "UNKNOWN")
        read_status = ("PARTIAL" if self.pages and any(item["status"] == "FAILED" for item in reads)
                       else "SUCCEEDED" if self.pages else "FAILED" if reads else "NOT_ATTEMPTED")
        status = ("FOUND" if has_relevant else "READ_FAILED" if read_status == "FAILED"
                  else "FAILED" if not successes and failures else "NO_RELEVANT_RESULTS"
                  if any(item.get("result_count") for item in successes) or self.pages
                  else "NO_RESULTS")
        summary = {"provider": self.last_provider if self.last_query else "DIRECT_URL",
                   "url": search_url(self.last_query, self.last_provider)
                   if self.last_query else "", "status": status}
        summary["search_status"] = search_status
        summary["relevance_status"] = relevance
        summary["read_status"] = read_status
        summary["citation_status"] = self.web_citation_status if self.pages else "UNSUPPORTED"
        if self.last_error:
            summary["error_code"] = self.last_error
        return summary
