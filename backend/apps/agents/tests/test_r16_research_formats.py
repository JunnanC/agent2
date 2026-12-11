"""Source-bound quotation formats; valid layout never authorizes invented text."""

import pytest

from apps.agents.tests.test_r9_evidence import QUOTE, TITLE, URL, web_research


@pytest.mark.parametrize('quote', [
    f'原句：[1] “{QUOTE}”',
    f'原文：[1] "{QUOTE}"',
    f'[1] “{QUOTE}”',
    f'“{QUOTE}” [1]',
    f'原句："{QUOTE}" [1]',
])
def test_reference_before_or_after_original_sentence(quote: str) -> None:
    body = quote + f'\n\n来源：\n[1] {TITLE} — {URL}'
    assert web_research().validate_answer(body) == 'SUPPORTED'
    forged = body.replace(QUOTE, 'Python sorts are never stable.')
    assert web_research().validate_answer(forged) == 'UNSUPPORTED'
    assert web_research().validate_answer(body.replace(TITLE, 'Forged title')) == 'UNSUPPORTED'
    assert web_research().validate_answer(body.replace('[1]', '[999]', 1)) == 'UNSUPPORTED'


def test_real_candidate_paraphrase_and_python_literals_are_not_verbatim_claims() -> None:
    body = (f'> {QUOTE} [1]\n\n稳定性只能保证“键相同的记录不乱”，不能保证“后一次不改变结果”。'
            '\n```python\ndata = [("a", 2), ("b", 1)]\nprint(data[1])\n```'
            '\n这是 `data[0]` 的例子。'
            f'\n[1] {TITLE} — {URL}')
    research = web_research()
    assert research.validate_answer(body) == 'SUPPORTED'
    assert [check['quote'] for check in research.citation_checks
            if check.get('kind') != 'SOURCE_METADATA'] == [QUOTE]
    assert research.validate_answer(body + '\n原句：“伪造原句内容”') == 'UNSUPPORTED'
    assert research.validate_answer(body + '\n“伪造原句内容” [1]') == 'UNSUPPORTED'


def test_transient_read_retry_uses_the_same_budget_and_source_identity() -> None:
    from unittest.mock import Mock

    from apps.agents.course_research import CourseResearch
    from apps.agents.web_pages import PageReadError, WebPage

    reader = Mock(side_effect=[PageReadError('read_timeout'), WebPage(URL, TITLE, QUOTE)])
    research = CourseResearch(read=reader)
    research.add_requested_urls('Python sorted stability ' + URL)
    research.execute('read_web_page', {'source_id': 'web:1'})
    assert research.needs_read and research.next_source_id() == 'web:1'
    research.execute('read_web_page', {'source_id': 'web:1'})
    assert research.read_count == 2 and research.read_attempts['web:1'] == 2
    assert research.validate_answer(f'> {QUOTE} [1]') == 'SUPPORTED'
    assert research.execute('read_web_page', {'source_id': 'web:1'})['error'] == 'already_attempted'
