"""Conservative topic matching and verbatim, source-bound web evidence."""

import re
from urllib.parse import urlsplit

from .ports import RetrievalCandidate

STOP = set()
STOP.update([
    "a", "an", "and", "are", "as", "be", "by", "for", "from", "how", "in", "is", "of", "on", "or",
    "the", "to", "what", "with",
])
STOP.update([
    "official", "documentation", "docs", "document", "please", "read", "search",
    "javascript", "java",
])
STOP.update(["title", "url", "english", "source", "give", "actual"])
ALIASES = {"sorted": "sort", "sorting": "sort", "sorts": "sort",
           "stability": "stable", "稳定性": "stable", "稳定": "stable", "排序": "sort"}


def terms(text: str) -> set[str]:
    tokens = re.findall(r'[a-zA-Z][a-zA-Z0-9_]+', text.lower())
    tokens.extend(word for word in ALIASES if re.search(r'[\u4e00-\u9fff]', word) and word in text)
    return {ALIASES.get(word, word) for word in tokens if word not in STOP}


def relevant(query: str, row: RetrievalCandidate, *, body: bool = False) -> bool:
    # URL/host and language names are discovery hints, never proof of body relevance.
    wanted = terms(query)
    text = f'{row.title} {row.snippet}' if not body else row.snippet
    found = terms(text)
    if wanted:
        matches = wanted & found
        if {'sort', 'stable'} <= wanted:
            if re.search(r'\b(?:no|not|without)\b.{0,20}\b(?:sort|stable)', text, re.I):
                return False
            return {'sort', 'stable'} <= found or ('sort' in found and 'howto' in text.lower())
        return bool(matches)
    # Short non-English queries still need content overlap; do not accept every hit.
    chinese = re.findall(r'[\u4e00-\u9fff]{2,}', query)
    if chinese:
        return any(word in text for word in chinese)
    return any(word in text.lower() for word in re.findall(r'[a-z]{3,}', query.lower()))


def navigation_link(query: str, label: str, url: str) -> bool:
    return relevant(query, RetrievalCandidate('', label, '', 0, url=url)) or bool(
        re.search(r'\b(documentation|docs|howto|tutorials?)\b|文档|教程',
                  label + ' ' + urlsplit(url).path, re.I)
    )


def normalized(text: str) -> str:
    return re.sub(r'\s+', ' ', text).strip()


def quote_spans(body: str) -> list[tuple[str, int | None]]:
    quotes = []
    for match in re.finditer(r'\[(\d+)\]\s*([^\n]+)', body):
        quote = match[2].strip().strip('"“”>')
        if len(quote) >= 12:
            quotes.append((quote, int(match[1])))
    for match in re.finditer(r'(?m)^>\s*(.+)|[“"]([^“”"\n]{12,})[”"]', body):
        quote = re.sub(r'\s*\[\d+\]', '', match[1] or match[2]).strip()
        tail = body[match.start():match.end() + 100]
        ref = re.search(r'\[(\d+)\]', tail)
        quotes.append((quote, int(ref[1]) if ref else None))
    return quotes
