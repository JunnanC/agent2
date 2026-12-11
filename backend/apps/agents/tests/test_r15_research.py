"""Public Python HTML graph captured by browser; controlled transport/model only."""
import json
from pathlib import Path
from typing import Any

import pytest

from apps.agents.course_research import CourseResearch
from apps.agents.ports import RetrievalCandidate
from apps.agents.tests.test_r9_evidence import QUOTE, TITLE, URL, web_research
from apps.agents.web_pages import WebPage


def captured_research() -> CourseResearch:
    rows = json.loads(
        (Path(__file__).parent / "fixtures/r15-python-discovery.json").read_text("utf-8")
    )
    pages = {
        row["url"]: WebPage(row["url"], row["title"], row["text"], tuple(map(tuple, row["links"])))
        for row in rows
    }

    def read(url: str) -> WebPage:
        key = (
            url
            if url in pages
            else "https://docs.python.org/3/"
            if url == "https://docs.python.org"
            else url.replace("/index.html", "/")
        )
        return pages[key]

    research = CourseResearch(
        search=lambda *a, **kw: [
            RetrievalCandidate(
                "root", "Welcome to Python.org", "Python homepage", 0, url="https://www.python.org/"
            ),
            RetrievalCandidate(
                "download",
                "Download Python",
                "Downloads",
                0,
                url="https://www.python.org/downloads/",
            ),
        ],
        read=read,
    )
    research.add_requested_urls(
        "请搜索Python官方文档，查明sorted()是否保证稳定性，并发现说明稳定排序的具体文档正文。请引用已读取正文中的英文原句并给出来源，不预设目标URL。"
    )
    return research


def test_captured_real_navigation_reaches_sorting_before_read_budget_exhausts() -> None:
    research = captured_research()
    research.execute("search_web", {"query": "Python sorted() stable sort official documentation"})
    while research.needs_read:
        research.execute("read_web_page", {"source_id": research.next_source_id()})
    assert any(row.url == URL for row in research.pages.values())
    assert len(research.attempted) <= research.max_reads
    assert len({row.url for row in research.pages.values()}) == len(research.pages)
    summary = research.summary()
    assert summary is not None and summary["relevance_status"] == "RELEVANT"


@pytest.mark.parametrize(
    "body",
    [
        f"排序保持相等键的原顺序 [1]。\n\n> **{QUOTE}** [1]\n\n来源：\n[1] {TITLE} — {URL}",
        f"原句：\n> {QUOTE}\n> [1]\n\n来源：\n1. [{TITLE}]({URL})",
    ],
)
def test_visible_verbatim_markdown_and_quote_block_reference(body: str) -> None:
    assert web_research().validate_answer(body) == "SUPPORTED"


def test_rejected_quote_is_not_exposed_through_public_source_metadata() -> None:
    research = web_research()
    forged = "An invented original sentence that was never read."
    assert research.validate_answer(f"> {forged} [1]") == "UNSUPPORTED"
    assert forged not in json.dumps(research.sources())
    assert forged in json.dumps(research.citation_checks)


@pytest.mark.parametrize(
    "body,category",
    [
        (f"> {QUOTE} [999]", "UNKNOWN_REFERENCE"),
        ("> Invented original. [1]", "QUOTE_NOT_VERBATIM"),
        (f"> {QUOTE} [1]\n[1] Made up title — {URL}", "SOURCE_METADATA_MISMATCH"),
        (f"> {QUOTE} [1]\nhttps://example.org/unauthorized", "UNAUTHORIZED_SOURCE_URL"),
        (f"> {QUOTE}\n\n[1] {TITLE} — {URL}", "UNBOUND_QUOTE"),
    ],
)
def test_failures_are_classified_and_private_candidate_diagnostics_are_opt_in(
    tmp_path: Path, body: str, category: str
) -> None:
    from hashlib import sha256

    from django.test import override_settings

    from apps.agents.tests.test_r9_evidence import final_answer

    research = web_research()
    with override_settings(PRIVATE_AI_DIAGNOSTICS_DIR=str(tmp_path)):
        reply, deltas, _ = final_answer(research, [], [body, body])
    assert reply.body == "本次回答未能正常生成，请重试。"
    assert deltas == [reply.body]
    records = [json.loads(p.read_text("utf-8")) for p in tmp_path.glob("research-answer-*.json")]
    assert len(records) == 2
    for record in records:
        assert record["candidate"] == body
        assert record["candidate_sha256"] == sha256(body.encode("utf-8")).hexdigest()
        assert any(check["failure_code"] == category for check in record["citation_checks"])
        assert record["sources"][0]["evidence"] == QUOTE
    assert "candidate" not in research.diagnostics[-1]
    with override_settings(PRIVATE_AI_DIAGNOSTICS_DIR=""):
        final_answer(web_research(), [], [body, body])
    assert len(list(tmp_path.iterdir())) == 2


def test_full_model_tool_loop_uses_discovered_number_not_read_order() -> None:
    from types import SimpleNamespace
    from unittest.mock import Mock

    from apps.agents.research_answer import research_answer

    research = captured_research()
    planner = Mock()
    planner.invoke.return_value = SimpleNamespace(content="", tool_calls=[], usage_metadata={})
    bound = Mock()
    bound.bind_tools.return_value = planner
    final = Mock()

    def stream(messages: Any) -> Any:
        source = next(s for s in research.sources() if s["url"] == URL)
        return iter([
            SimpleNamespace(content=f"> {QUOTE} [{source['reference']}]", usage_metadata={})
        ])

    final.stream.side_effect = stream
    model = Mock()
    model.bind.side_effect = lambda **kw: bound if kw["max_tokens"] <= 256 else final
    deltas: list[str] = []
    reply = research_answer(
        model=model,
        model_name="controlled",
        max_tokens=4096,
        timeout=30,
        mode="KNOWLEDGE_QA",
        prompt=research.prompt,
        context=[],
        research=research,
        on_delta=deltas.append,
        history=[],
    )
    assert reply.citation_status == "CITED"
    assert deltas == [reply.body]
    assert len(research.calls) <= research.max_calls
    assert len(research.attempted) == 4
    assert research.citation_checks[0]["reference"] > 1


@pytest.mark.parametrize(
    "body,expected",
    [
        ("The sort is\nstable, preserving equal keys in their original order.", True),
        ("Python 3.15 (stable)\n\nSorting Techniques\n\nOther guides", False),
        ("Sorts are not stable.", False),
    ],
)
def test_body_relevance_requires_sort_stability_in_the_same_evidence_context(
    body: str, expected: bool
) -> None:
    from apps.agents.research_evidence import relevant

    row = RetrievalCandidate("read", "Python documentation", body, 0)
    assert relevant("Python sorted 排序稳定性", row, body=True) is expected


def test_evidence_keeps_the_definition_after_the_guarantee() -> None:
    research = web_research()
    row = RetrievalCandidate(
        "web:1", TITLE, QUOTE + " That means equal keys preserve the original order.", 0, url=URL
    )
    assert "That means equal keys preserve the original order." in research._evidence(row)


def test_consecutive_block_quotes_keep_their_individual_source_numbers() -> None:
    research = CourseResearch()
    research.authorize_context([
        RetrievalCandidate("course:one", "One", QUOTE, 1),
        RetrievalCandidate("course:two", "Two", "Equal keys retain their original order.", 1),
    ])
    body = f"> {QUOTE} [1]\n> Equal keys retain their original order. [2]"
    assert research.validate_answer(body) == "SUPPORTED"
    forged = f"> {QUOTE} [1]\n> Invented second quotation. [2]"
    assert research.validate_answer(forged) == "UNSUPPORTED"
