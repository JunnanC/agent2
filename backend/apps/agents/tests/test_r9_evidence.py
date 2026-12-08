"""Controlled evidence regression; no network or real model calls."""

from types import SimpleNamespace
from unittest.mock import Mock

from apps.agents.course_research import CourseResearch
from apps.agents.ports import RetrievalCandidate
from apps.agents.research_answer import research_answer
from apps.agents.web_pages import WebPage

QUOTE = 'Sorts are guaranteed to be stable.'
URL = 'https://docs.python.org/3/howto/sorting.html'
TITLE = 'Sorting Techniques — Python documentation'


def web_research(offset=0):
    research = CourseResearch(citation_offset=offset, read=lambda _: WebPage(URL, TITLE, QUOTE))
    research.add_requested_urls(f'Python sorted stability {URL}')
    research.execute('read_web_page', {'source_id': 'web:1'})
    return research


def test_web_quote_with_source_list():
    research = web_research()
    body = f'> {QUOTE} [1]\n\n来源：\n[1] {TITLE} — {URL}'
    assert research.validate_answer(body) == 'SUPPORTED'
    research = web_research()
    body = f'> {QUOTE} [1]\n\n来源：[1] {TITLE} — {URL}'
    assert research.validate_answer(body) == 'SUPPORTED'


def final_answer(research, context, outputs):
    planner = Mock()
    planner.invoke.return_value = SimpleNamespace(tool_calls=[], content='', usage_metadata={})
    base = Mock()
    base.bind_tools.return_value = planner
    final = Mock()
    final.stream.side_effect = [iter([SimpleNamespace(content=body, usage_metadata={})])
                                for body in outputs]
    model = Mock()
    model.bind.side_effect = lambda **kw: base if kw['max_tokens'] <= 256 else final
    deltas = []
    reply = research_answer(model=model, model_name='controlled', max_tokens=4096, timeout=30,
                            mode='KNOWLEDGE_QA', prompt='解释排序稳定性', context=context,
                            research=research, on_delta=deltas.append, history=[])
    return reply, deltas, final


def test_course_quote_generation():
    context = [RetrievalCandidate('course:authorized', '课程讲义', QUOTE, 1)]
    research = CourseResearch(citation_offset=1, search=Mock())
    body = f'> {QUOTE} [1]'
    reply, deltas, final = final_answer(research, context, [body, body])
    assert reply.body == body
    assert reply.citation_status == 'CITED'
    assert deltas == [body]
    assert final.stream.call_count == 1
    research.search.assert_not_called()


def test_unsupported_course_quote_is_retried_and_never_streamed():
    context = [RetrievalCandidate('course:authorized', '课程讲义', QUOTE, 1)]
    research = CourseResearch(citation_offset=1, search=Mock())
    body = '> Fabricated course wording is supported. [1]'
    reply, deltas, final = final_answer(research, context, [body, body])
    assert reply.body == '本次回答未能正常生成，请重试。'
    assert reply.citation_status == 'NO_RELIABLE_SOURCE'
    assert deltas == [reply.body]
    assert final.stream.call_count == 2


def test_reject_wrong_course_quote_and_unknown_number():
    context = [RetrievalCandidate('course:authorized', '课程讲义', QUOTE, 1)]
    research = CourseResearch()
    research.authorize_context(context)
    assert research.validate_answer(
        '> Fabricated course wording is supported. [1]'
    ) == 'UNSUPPORTED'
    assert research.validate_answer(f'> {QUOTE} [2]') == 'UNSUPPORTED'


def test_wrong_source_metadata_is_not_accepted_as_quote_or_source():
    research = web_research()
    body = '> Fabricated wording for source [1]\n\n[1] A different title — https://example.org/fake'
    assert research.validate_answer(body) == 'UNSUPPORTED'


def test_web_quote_and_authorized_course_quote_keep_distinct_references():
    context = [RetrievalCandidate('course:authorized', '课程讲义', 'Course material verbatim.', 1)]
    research = web_research(offset=1)
    research.authorize_context(context)
    body = ('> Course material verbatim. [1]\n\n> Sorts are guaranteed to be stable. [2]\n\n'
            f'[1] 课程讲义\n[2] {TITLE} — {URL}')
    assert research.validate_answer(body) == 'SUPPORTED'
    assert research.web_citation_status == 'SUPPORTED'
