"""Controlled pages and model candidates, using the original R12 prompts."""

import json
import os
from pathlib import Path

from apps.agents.course_research import CourseResearch
from apps.agents.ports import RetrievalCandidate
from apps.agents.tests.test_r9_evidence import QUOTE, TITLE, URL, final_answer, web_research
from apps.agents.web_pages import WebPage


def record(name, result):
    if directory := os.environ.get('R12_EVIDENCE_DIR'):
        Path(directory).mkdir(parents=True, exist_ok=True)
        Path(directory, name + '.json').write_text(json.dumps(result, ensure_ascii=False,
                                                             indent=2), encoding='utf8')


def test_directory_is_a_discovery_page_and_target_link_has_priority():
    prompt = ('回归R12场景A：本次不提供URL。请实际联网搜索Python官方文档中 sorted() '
              '排序稳定性的说明，先发现相关的官方具体页面，再读取页面正文。'
              '请给出页面标题、可点击的官方URL、关于稳定性的英文原文引用及对应来源编号。'
              '不要仅提供文档首页，不要凭记忆补写引用。请说明实际搜索与正文读取的结果。')
    directory_url = 'https://docs.python.org/3/howto/'
    directory = WebPage(directory_url, 'Python HOWTOs', 'Python HOWTOs\nSorting Techniques', (
        ('https://www.python.org/downloads/', 'Downloads'),
        ('https://docs.python.org/3/', 'Documentation'),
        (URL, 'Sorting Techniques'),
    ))
    research = CourseResearch(
        search=lambda *a, **k: [RetrievalCandidate('s', 'Python HOWTOs',
            'Sorting Techniques', 1, url=directory_url)],
        read=lambda url: directory if url == directory_url else WebPage(URL, TITLE, QUOTE),
    )
    research.add_requested_urls(prompt)
    research.execute('search_web', {'query': 'Python sorted stability'})
    first = research.execute('read_web_page', {'source_id': 'web:1'})
    before = research.summary()
    next_id = research.next_source_id() if research.needs_read else None
    next_url = research.results[next_id].url if next_id else None
    record('discovery', {'prompt': prompt, 'directory_read': first,
        'after_directory': before, 'next_url': next_url, 'calls': research.calls})
    assert before['relevance_status'] != 'RELEVANT'
    assert next_url == URL
    research.execute('read_web_page', {'source_id': next_id})
    assert research.summary()['relevance_status'] == 'RELEVANT'
    assert len(research.attempted) <= research.max_reads


def test_plain_original_sentence_with_normal_source_list_is_supported():
    research = web_research()
    body = f'{QUOTE} [1]\n\n[1] {TITLE} — {URL}'
    status = research.validate_answer(body)
    record('plain-source-list', {'candidate': body, 'status': status,
        'checks': research.citation_checks, 'summary': research.summary()})
    assert status == 'SUPPORTED'


def test_numbered_quoted_sentence_is_not_double_counted_with_quote_marks():
    research = web_research()
    body = f'[1] "{QUOTE}"\n\n[1] {TITLE} — {URL}'
    status = research.validate_answer(body)
    record('numbered-source-quote', {'candidate': body, 'status': status,
        'checks': research.citation_checks})
    assert status == 'SUPPORTED'


def test_plain_forged_wrong_number_and_unread_quotes_remain_rejected():
    for body in [
        'Python sorted() is never stable. [1]',
        f'{QUOTE} [9]',
        f'{QUOTE} [1]\n\n[1] Invented source title — {URL}',
        f'{QUOTE} [1]\n\n[1] {TITLE} — https://example.org/unauthorized',
    ]:
        assert web_research().validate_answer(body) == 'UNSUPPORTED'
    unread = CourseResearch()
    unread.add_requested_urls('Python sorted stability ' + URL)
    assert unread.validate_answer(f'{QUOTE} [1]') == 'UNSUPPORTED'
    assert CourseResearch().validate_answer('Course material verbatim. [1]') == 'UNSUPPORTED'


def test_two_line_list_final_answer_and_rejection_diagnostics():
    research = web_research()
    body = f'{QUOTE} [1]\n[1] {TITLE} — {URL}'
    reply, deltas, final = final_answer(research, [], [body])
    assert reply.body == body and reply.citation_status == 'CITED'
    assert deltas == [body] and final.stream.call_count == 1
    decision = research.diagnostics[-1]
    assert decision['status'] == 'ACCEPTED'
    assert len(decision['candidate_sha256']) == 64
    record('source-list-final-answer', {'candidate': body, 'reply': reply.body,
        'diagnostics': research.diagnostics, 'summary': research.summary()})
    research = web_research()
    forged = 'Python sorted() is never stable. [1]'
    reply, deltas, _ = final_answer(research, [], [forged, forged])
    assert reply.citation_status == 'NO_RELIABLE_SOURCE'
    assert forged not in deltas
    assert all(d['error_code'] == 'UNSUPPORTED_CITATION' for d in research.diagnostics
               if d.get('operation') == 'ANSWER')


def test_late_discovered_target_is_not_lost_to_old_navigation_capacity():
    research = CourseResearch()
    research.prompt = 'Python sorted stability'
    for i in range(9):
        research.results[f'web:{i + 1}'] = RetrievalCandidate(
            f'web:{i + 1}', 'Documentation home', '', 0, url=f'https://example.org/{i}')
    links = research._discover(WebPage('https://docs.python.org/3/howto/',
        'Python HOWTOs', 'Sorting Techniques', ((URL, 'Sorting Techniques'),)))
    assert any(row['url'] == URL for row in links)
    assert research.results[research.next_source_id()].url == URL
