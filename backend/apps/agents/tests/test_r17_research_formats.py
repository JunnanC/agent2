"""Controlled complete answers; historical rejected candidates remain unknown."""

from typing import Any

import pytest

from .test_r9_evidence import QUOTE, TITLE, URL, final_answer, web_research


@pytest.mark.parametrize('quote', [
    f'原句：[1] “{QUOTE}”', f'“{QUOTE}” [1]',
    f'- [1] “{QUOTE}”', f'- **[1]** “{QUOTE}”',
    f'1. [1] “{QUOTE}”', f'**原句：** [1] “{QUOTE}”',
    f'__原句：__ __[1]__ “{QUOTE}”',
])
@pytest.mark.parametrize('sources', [
    '', f'\n\n来源：\n[1] {TITLE} — {URL}',
    f'\n\n来源：\n[1] [{TITLE}]({URL})',
])
def test_legal_answer_layouts_keep_real_evidence_and_diagnostics(quote: Any, sources: Any) -> None:
    body = quote + '\n\n稳定排序保留等键记录的相对顺序。' + sources
    research = web_research()
    reply, deltas, _model = final_answer(research, [], [body])
    assert reply.body == body and deltas == [body] and reply.citation_status == 'CITED'
    assert research.summary()['citation_status'] == 'SUPPORTED'
    assert research.diagnostics[-1]['status'] == 'ACCEPTED'
    assert research.sources()[0]['url'] == URL
    assert any(check['quote'] == QUOTE and check['supported']
               for check in research.citation_checks)
    assert research.validate_answer(body.replace(QUOTE, 'Sorts reverse equal elements.')) == (
        'UNSUPPORTED'
    )
    assert research.validate_answer(body.replace('[1]', '[999]', 1)) == 'UNSUPPORTED'


def test_numbered_plain_and_markdown_source_titles_cannot_hide_forgery() -> None:
    for metadata in [f'1. {TITLE} — {URL}', f'- [1] [{TITLE}]({URL})']:
        body = f'“{QUOTE}” [1]\n\n来源：\n{metadata}'
        assert web_research().validate_answer(body) == 'SUPPORTED'
        assert web_research().validate_answer(body.replace(TITLE, 'Forged title')) == 'UNSUPPORTED'
