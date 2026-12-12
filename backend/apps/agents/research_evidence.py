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
            # A version selector saying "stable" and an unrelated sorting link
            # on an index are not evidence of sorting stability.
            if body:
                return any({'sort', 'stable'} <= terms(part) for part in re.split(
                    r'\n{2,}|(?<=[.!?。！？])\s+', text))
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


def citation_prose(text: str, *, inline: bool = False) -> str:
    """Code examples contain string literals and subscripts, not source claims."""
    text = re.sub(r'(?ms)^[ \t]*(`{3,}|~{3,})[^\n]*\n.*?^[ \t]*\1[^\n]*(?:\n|$)',
                  lambda match: '\n' * match[0].count('\n'), text)
    if inline:
        text = re.sub(r'(`+)[^`\n]+\1', '', text)
    return text


def source_entries(body: str) -> list[tuple[int, str]]:
    """Recognize reference definitions, retaining their text for metadata validation."""
    return [(int(match[1] or match[2]), match[3].strip()) for match in re.finditer(
        r'(?im)^\s*(?:(?:来源|参考来源|sources?)\s*[:：]\s*)?'
        r'(?:[-*]\s+)?(?:\[(\d+)\]|(\d+)[.)])\s*:?\s*([^\n]*https?://[^\n]+)', body,
    )]


def quote_spans(body: str) -> list[tuple[str, int | None]]:
    body = citation_prose(body)
    # A reference on a continuation of the same blockquote belongs to that
    # block. A following paragraph remains a separate, unbound citation.

    def join_block(match: re.Match[str]) -> str:
        joined: list[str] = []
        pending: list[str] = []
        for line in match[0].splitlines():
            text = re.sub(r'^[ \t]*>\s*', '', line)
            pending.append(text)
            # A numbered quotation ends its own segment even when the next
            # quotation immediately follows in the same Markdown block.
            if re.search(r'\[\d+\]', text):
                joined.append('> ' + ' '.join(pending))
                pending = []
        if pending:
            joined.append('> ' + ' '.join(pending))
        return '\n'.join(joined)

    body = re.sub(r'(?m)^[ \t]*>[^\n]*(?:\n[ \t]*>[^\n]*)+', join_block, body)
    quotes: list[tuple[str, int | None]] = []
    metadata = {f'[{ref}]': text for ref, text in source_entries(body)}
    for line in body.splitlines():
        if any(text in line for text in metadata.values()):
            continue
        # Markdown list markers and emphasis are presentation, not part of a
        # reference or a verbatim sentence. Preserve every quoted word.
        line = re.sub(r'^\s*(?:[-*+]\s+|\d+[.)]\s+)', '', line)
        line = re.sub(r'(\*\*|__)\s*(\[\d+\])\s*\1', r'\2', line)
        line = re.sub(r'(\*\*|__)((?:原文|原句|引文|quote)\s*[:：]?)\1', r'\2', line,
                      flags=re.I)
        inline = re.match(
            r'^\s*(?:(?:原文|原句|引文|quote)\s*[:：]\s*)?'
            r'(?:[-*]\s+)?\[(\d+)\]\s+([^\n]+)', line,
        )
        if (inline and not re.search(r'[“”"]', inline[2])
                and 'http://' not in inline[2] and 'https://' not in inline[2]):
            quote = inline[2].strip().strip('"“”>')
            if len(quote) >= 12:
                quotes.append((quote, int(inline[1])))
        # A reference on the following paragraph must never bind this quote.
        prefix = re.match(
            r'^\s*(?:(?:原文|原句|引文|quote)\s*[:：]\s*)?'
            r'\[(\d+)\]\s*[:：]?\s+(.+)', line, re.I,
        )
        matches = list(re.finditer(r'^[ \t]*>\s*(.+)|[“"]([^“”"\n]+)[”"]', line))
        if prefix and not matches:
            quotes.append((prefix[2].strip(), int(prefix[1])))
        for match in matches:
            if any(start <= match.start() and match.end() <= end
                   for start, end in (m.span() for m in re.finditer(r'(`+)[^`\n]+\1', line))):
                continue
            refs = re.findall(r'\[(\d+)\]', match[0] + line[match.end():])
            if not refs and prefix:
                refs = [prefix[1]]
            quote = re.sub(r'\s*\[\d+\]', '', match[1] or match[2]).strip()
            if not refs and match[1] is None:
                explicit = re.search(r'原句|原文|引文|quote|verbatim', line[:match.start()], re.I)
                sentence = bool(re.search(r'[A-Za-z].*\s+[A-Za-z]', quote))
                if not explicit and not sentence:
                    # Chinese emphasis/concept labels and short string literals
                    # are not verbatim source assertions. Explicit quotations,
                    # numbered quotations and blockquotes still require evidence.
                    continue
            for ref in refs or [None]:
                quotes.append((quote, int(ref) if ref is not None else None))
        # A plain English source sentence with a suffix number is still a
        # verbatim claim. It receives the same source-bound check as a quote.
        suffix = re.fullmatch(r'\s*([A-Za-z][^\n]+?)\s*\[(\d+)\]\s*[。.]?\s*', line)
        if suffix and not matches and not inline:
            quote = suffix[1].strip()
            if not re.search(r'https?://|\[\d+\]|[\u4e00-\u9fff]', quote):
                quotes.append((quote, int(suffix[2])))
    return list(dict.fromkeys(quotes))


def visible_quote(text: str) -> str:
    """Compare rendered quote text; never drop words, punctuation or code content."""
    text = text.strip()
    if len(text) >= 2 and (text[0], text[-1]) in {('“', '”'), ('"', '"')}:
        text = text[1:-1].strip()
    text = re.sub(r'(\*\*|__|`)(.+?)\1', r'\2', text)
    return re.sub(r'(?<!\w)([*_])(\S(?:.*?\S)?)\1(?!\w)', r'\2', text)
