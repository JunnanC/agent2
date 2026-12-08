"""Real generation/validation/persistence/serialization; only external I/O mocked."""

import json
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.test import TestCase
from rest_framework.renderers import JSONRenderer

from apps.agents.models import AgentSource, AgentSourceVersion
from apps.agents.ports import RetrievalCandidate
from apps.agents.research_answer import research_answer
from apps.agents.serializers import message_data
from apps.agents.services import (
    create_agent_session,
    enqueue_agent_message,
    process_agent_message,
)
from apps.agents.tests import test_web_search as fixtures
from apps.agents.web_pages import PageReadError, WebPage

URL = 'https://docs.example.edu/r10-python-direct'
QUOTE = 'Python is a programming language.'
COURSE = '课程正文：Python是一种编程语言。'


class DirectResearchFlowTests(TestCase):
    setUp = fixtures.CourseSearchFlowTests.setUp

    def run_case(self, case, *, page_text=QUOTE, body=None, course=False, partial=False,
                 read_error=False, direct=True):
        candidates = []
        if course:
            source = AgentSource.objects.create(course=self.course, knowledge_base=self.knowledge,
                title='课程讲义', source_type='STATIC', status='ACTIVE')
            version = AgentSourceVersion.objects.create(source=source, version_no=1,
                digest_sha256='c' * 64, status='INDEXED')
            candidates = [RetrievalCandidate(version.public_id, source.title, COURSE, 1)]
        session = create_agent_session(actor=self.student, course_id=self.course.public_id,
                                      mode='KNOWLEDGE_QA', context=self.context)
        prompt = '请读取Python原文 ' + URL if direct else '解释课程中的Python'
        if partial:
            prompt += ' https://docs.example.edu/r10-python-failed'
        with patch('apps.agents.tasks.run_agent_message.apply_async'):
            question = enqueue_agent_message(actor=self.student, session_id=session.public_id,
                                            body=prompt, context=self.context)
        reference = 2 if course else 1
        body = body or (f'> {COURSE} [1]\n\n' if course else '') + f'> {QUOTE} [{reference}]'
        planner = Mock()
        planner.invoke.return_value = SimpleNamespace(tool_calls=[], content='', usage_metadata={})
        base = Mock()
        base.bind_tools.return_value = planner
        # Partial success is reachable: the planner explicitly reads both URLs
        # before responding, rather than stopping after the first relevant page.
        if partial:
            planner.invoke.side_effect = [
                SimpleNamespace(tool_calls=[{'name': 'read_web_page', 'args': {'source_id': key}}],
                                content='', usage_metadata={})
                for key in ['web:1', 'web:2']
            ] + [SimpleNamespace(tool_calls=[], content='', usage_metadata={})]
        final = Mock()
        final.stream.side_effect = lambda *_: iter([
            SimpleNamespace(content=body, usage_metadata={}),
        ])
        model = Mock()
        model.bind.side_effect = lambda **kwargs: base if kwargs['max_tokens'] <= 256 else final
        deltas = []

        def complete(**kwargs):
            return research_answer(model=model, model_name='controlled', max_tokens=4096,
                timeout=10, mode='KNOWLEDGE_QA', prompt=question.body,
                context=kwargs['context'], research=kwargs['research'], on_delta=deltas.append,
                history=[])

        def read(url):
            if read_error or url.endswith('-failed'):
                raise PageReadError('read_timeout')
            return WebPage(url, 'Python documentation', page_text)

        with (
            patch('apps.agents.services.KeywordKnowledgeRetriever.search', return_value=candidates),
            patch('apps.agents.services.source_text', return_value=COURSE),
            patch('apps.agents.services.baidu_search') as search,
            patch('apps.agents.services.read_web_page', side_effect=read) as reader,
            patch('apps.agents.services.ApprovedModelGateway.complete', side_effect=complete),
        ):
            answer = process_agent_message(message_id=question.public_id, trace_id='r10-' + case)
        answer.refresh_from_db()
        data = json.loads(JSONRenderer().render(message_data(answer)))
        evidence = {'case': case, 'prompt': prompt, 'response': data,
                    'search_calls': search.call_count, 'read_calls': reader.call_count,
                    'final_calls': final.stream.call_count, 'deltas': deltas}
        if directory := os.environ.get('R10_EVIDENCE_DIR'):
            Path(directory, case + '-response.json').write_text(
                json.dumps(evidence, ensure_ascii=False, indent=2), encoding='utf8')
        assert search.call_count == 0
        assert data['web_search'] is None
        assert deltas == [data['body']]
        assert data['research_diagnostics']['message_id'] == answer.public_id
        if direct:
            assert data['research_status'] is not None
            assert data['research_status']['search_status'] == 'NOT_ATTEMPTED'
            assert data['research_status']['provider'] == 'DIRECT_URL'
            assert data['research_status']['url'] == ''
        return data, final

    def test_direct_success(self):
        data, final = self.run_case('direct-success')
        assert data['body'] == f'> {QUOTE} [1]'
        assert data['citation_status'] == 'CITED'
        assert data['research_status']['read_status'] == 'SUCCEEDED'
        assert data['research_status']['relevance_status'] == 'RELEVANT'
        assert data['research_status']['citation_status'] == 'SUPPORTED'
        assert data['web_sources'][0]['citations'][0]['supported'] is True
        assert final.stream.call_count == 1

    def test_direct_read_failure(self):
        data, _ = self.run_case('direct-failure', read_error=True,
                               body='未能读取网页正文，暂时无法核实。')
        assert data['research_status']['status'] == 'READ_FAILED'
        assert data['research_status']['read_status'] == 'FAILED'
        assert data['research_status']['relevance_status'] == 'UNKNOWN'
        assert data['citation_status'] == 'NO_RELIABLE_SOURCE'
        assert data['web_sources'] == []
        assert any(step.get('error_code') == 'read_timeout'
                   for step in data['research_diagnostics']['steps'])

    def test_direct_unrelated_body(self):
        data, _ = self.run_case('direct-unrelated', page_text='A recipe for tomato soup.',
                               body='该页面与Python问题无关，不能作为依据。')
        assert data['research_status']['read_status'] == 'SUCCEEDED'
        assert data['research_status']['relevance_status'] == 'NO_RELEVANT_RESULTS'
        assert data['research_status']['citation_status'] != 'SUPPORTED'
        assert data['citation_status'] == 'NO_RELIABLE_SOURCE'

    def test_direct_fabricated_quote_retried_and_not_exposed(self):
        data, final = self.run_case('direct-unsupported', body='> Python is a snake only. [1]')
        assert final.stream.call_count == 2
        assert data['body'] == '本次回答未能正常生成，请重试。'
        assert data['citation_status'] == 'NO_RELIABLE_SOURCE'
        assert data['research_status']['read_status'] == 'SUCCEEDED'
        assert data['research_status']['citation_status'] != 'SUPPORTED'
        assert not any(c['supported'] for s in data['web_sources'] for c in s['citations'])

    def test_mixed_course_and_web_keep_numbering(self):
        data, _ = self.run_case('direct-mixed', course=True)
        assert data['body'] == f'> {COURSE} [1]\n\n> {QUOTE} [2]'
        assert data['citations'][0]['title'] == '课程讲义'
        assert data['web_sources'][0]['reference'] == 2
        assert data['research_status']['citation_status'] == 'SUPPORTED'

    def test_partial_direct_read_is_not_full_success(self):
        data, _ = self.run_case('direct-partial', partial=True)
        assert data['research_status']['read_status'] == 'PARTIAL'
        assert data['research_status']['citation_status'] == 'SUPPORTED'
        assert len(data['web_sources']) == 1
        reads = [s['status'] for s in data['research_diagnostics']['steps']
                 if s.get('operation') == 'READ']
        assert reads == ['SUCCEEDED', 'FAILED']

    def test_course_only_creates_no_web_state(self):
        data, _ = self.run_case('course-only', direct=False, course=True,
                               body=f'> {COURSE} [1]')
        assert data['citation_status'] == 'CITED'
        assert data['research_status'] is None
        assert data['web_sources'] == []
