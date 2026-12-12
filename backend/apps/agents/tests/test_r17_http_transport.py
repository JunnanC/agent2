"""Actual local HTTP byte reads, not deployed nginx/MySQL/AI validation."""

import json
from typing import Any
from unittest.mock import patch
from urllib.request import Request, urlopen

from django.test import LiveServerTestCase

from apps.agents.models import AgentMessage, RetrievalTrace
from apps.agents.services import create_agent_session
from apps.experiments.tests import test_workspace_assessment as workspace_fixtures

from . import test_agents as fixtures


class R17HTTPTransportTests(LiveServerTestCase):
    _login = workspace_fixtures.WorkspaceAssessmentTests._login

    def setUp(self) -> None:
        relay = patch('apps.core.tasks.relay_outbox.apply_async')
        relay.start()
        self.addCleanup(relay.stop)
        fixtures.AgentSafetyTests.setUp(self)

    def test_long_multibyte_history_reads_exact_content_length_through_http(self) -> None:
        client, _headers = self._login('USER', self.student.email)
        self.student.refresh_from_db()
        session = create_agent_session(actor=self.student, course_id=self.course.public_id,
                                       mode='KNOWLEDGE_QA', context=self.context)
        expected = []
        for index in range(35):
            body = f'{index}: 中文来源诊断与引用。' * 700
            message = AgentMessage.objects.create(session=session, role='ASSISTANT', body=body,
                body_digest='a' * 64, status='COMPLETE', trace_id='http-transport')
            expected.append((message.public_id, body))
            RetrievalTrace.objects.create(session=session, message=message, query_digest='a' * 64,
                scope_snapshot={'web_sources': [{'title': '来源', 'snippet': '原文' * 400}],
                                'research_diagnostics': [
                                    {'operation': 'READ', 'status': 'SUCCEEDED'},
                                ]}, trace_id='http-transport')
        cookie = '; '.join(f'{key}={value.value}' for key, value in client.cookies.items())
        cursor = ''
        actual: list[tuple[str, str]] = []
        receipts: list[dict[str, Any]] = []
        from urllib.parse import urlencode

        while True:
            request = Request(
                self.live_server_url + f'/api/v2/agent-sessions/{session.public_id}/messages'
                + ('?' + urlencode({'cursor': cursor}) if cursor else ''),
                headers={'Cookie': cookie, 'Host': 'student.localhost',
                         'X-Portal': 'USER', 'X-Proxy-Context': 'ingress-v1'},
            )
            with urlopen(request, timeout=10) as response:
                raw = response.read()
                assert response.status == 200
                declared = int(response.headers['Content-Length'])
                assert declared == len(raw)
                data = json.loads(raw)
                receipts.append({'declared': declared, 'actual': len(raw)})
            actual.extend((row['public_id'], row['body']) for row in data['data'])
            assert data['data'][-1]['research_diagnostics']['steps'][0]['status'] == 'SUCCEEDED'
            page = data['meta']['pagination']
            if not page['has_more']:
                break
            cursor = page['next_cursor']
        assert actual == expected
        assert len(receipts) > 1 and sum(r['actual'] for r in receipts) > 255517
        assert max(r['actual'] for r in receipts) < 206127
        print('R17_LOCAL_HTTP_BYTE_RECEIPTS=' + json.dumps(receipts))
