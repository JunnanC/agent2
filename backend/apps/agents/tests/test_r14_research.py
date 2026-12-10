"""Controlled source format and discovery counterexamples; no network/model evidence."""

import pytest

from apps.agents.course_research import CourseResearch, _query_variants
from apps.agents.ports import RetrievalCandidate
from apps.agents.tests.test_r9_evidence import QUOTE, TITLE, URL, final_answer, web_research
from apps.agents.web_pages import WebPage


@pytest.mark.parametrize(
    "body",
    [
        f"Python 的排序是稳定的 [1]。\n\n> {QUOTE} [1]",
        f"> {QUOTE} [1]\n\n来源：\n[1] [{TITLE}]({URL})",
        f"> {QUOTE} [1]\n\n来源：\n- [1] **{TITLE}** — {URL}",
        f'[1] "{QUOTE}"\n\n[1] {TITLE} — {URL}',
        f'> {QUOTE} [1]\n\n1. [{TITLE}]({URL})',
    ],
)
def test_normal_numbered_answer_and_source_lists_are_accepted(body: str) -> None:
    research = web_research()
    assert research.validate_answer(body) == "SUPPORTED"
    reply, deltas, _ = final_answer(research, [], [body])
    assert reply.citation_status == "CITED" and deltas == [body]
    assert research.diagnostics[-1]["candidate_sha256"]


@pytest.mark.parametrize(
    "body",
    [
        "> An invented English original sentence. [1]",
        f"> {QUOTE} [99]",
        f"> {QUOTE} [1]\n[1] [Fake title]({URL})",
        f"> {QUOTE} [1]\n[1] [{TITLE}](https://example.org/forged)",
        f'> {QUOTE} [1]\n1. [Fake title]({URL})',
    ],
)
def test_invalid_number_quote_or_metadata_remains_rejected(body: str) -> None:
    assert web_research().validate_answer(body) == "UNSUPPORTED"


def test_chinese_stability_query_retains_topic_in_official_search_rewrite() -> None:
    variants = _query_variants("搜索 Python 官方文档 sorted 排序稳定性")
    assert any(
        "stable" in query and "sort" in query and "site:docs.python.org" in query
        for query in variants
    )


def test_real_link_discovery_prioritizes_docs_over_language_homepage_noise() -> None:
    root = "https://www.python.org/"
    docs = "https://docs.python.org/3/"
    howto = "https://docs.python.org/3/howto/"
    pages = {
        root: WebPage(
            root,
            "Python",
            "Welcome to Python",
            (
                ("https://www.python.org/downloads/", "Python downloads"),
                ("https://jobs.python.org/", "Python jobs"),
                (docs, "Documentation"),
            ),
        ),
        docs: WebPage(docs, "Python documentation", "Documentation", ((howto, "Python HOWTOs"),)),
        howto: WebPage(
            howto, "Python HOWTOs", "Sorting Techniques", ((URL, "Sorting Techniques"),)
        ),
        URL: WebPage(URL, TITLE, QUOTE),
    }
    research = CourseResearch(
        search=lambda *a, **kw: [
            RetrievalCandidate("root", "Python", "Python homepage", 0, url=root)
        ],
        read=pages.__getitem__,
    )
    research.add_requested_urls("搜索Python官方文档sorted排序稳定性")
    research.execute("search_web", {"query": "Python 排序稳定性"})
    while research.needs_read:
        research.execute("read_web_page", {"source_id": research.next_source_id()})
    assert any(row.url == URL for row in research.pages.values())
    assert len(research.attempted) == 4
    summary = research.summary()
    assert summary is not None and summary["relevance_status"] == "RELEVANT"
