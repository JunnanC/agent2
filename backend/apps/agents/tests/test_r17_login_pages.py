"""Real auth services in an isolated DB; no claimed online/natural-expiry proof."""

import json
import time
from datetime import timedelta
from importlib import import_module
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import pytest
from asgiref.sync import async_to_sync
from django.conf import settings
from django.core.cache import caches
from django.test import TestCase
from django.utils import timezone

from apps.accounts.authentication import (
    SESSION_ABSOLUTE_EXPIRES_AT,
    SESSION_SECURITY_VERSION,
    SESSION_USER_ID,
)
from apps.accounts.services import revoke_all_sessions
from apps.agents.login_guard import login_valid, user_login_snapshot
from apps.agents.message_pages import message_page
from apps.agents.models import AgentMessage, RetrievalTrace
from apps.agents.services import create_agent_session, enqueue_agent_message, process_agent_message
from apps.agents.streaming import message_events, write_snapshot
from apps.agents.views import UserAgentMessagesView
from apps.core.errors import ResourceNotFound, StateConflict

from . import test_agents as fixtures


class R17LoginAndPagesTests(TestCase):
    setUp = fixtures.AgentSafetyTests.setUp

    def prepare(self) -> Any:
        session = create_agent_session(actor=self.student, course_id=self.course.public_id,
                                       mode='KNOWLEDGE_QA', context=self.context)
        store = import_module(settings.SESSION_ENGINE).SessionStore()
        store[SESSION_USER_ID] = self.student.pk
        store[SESSION_SECURITY_VERSION] = self.student.security_version
        store[SESSION_ABSOLUTE_EXPIRES_AT] = int(time.time()) + 3600
        store.save()
        snapshot = {**user_login_snapshot(self.student), 'session_key': store.session_key,
                    'absolute_expires_at': store[SESSION_ABSOLUTE_EXPIRES_AT]}
        message = enqueue_agent_message(actor=self.student, session_id=session.public_id,
            body='old-login-question', context=self.context, login_snapshot=snapshot)
        return session, message, snapshot, store

    def test_admin_revoke_stops_existing_sse_even_for_a_late_error_body(self) -> None:
        session, message, snapshot, _store = self.prepare()

        async def consume() -> Any:
            stream = message_events(actor=self.student, session_id=session.public_id,
                                    message_id=message.public_id, login_snapshot=snapshot)
            values = [await anext(stream), await anext(stream)]
            from asgiref.sync import sync_to_async
            await sync_to_async(revoke_all_sessions)(
                user=self.student, expected_version=self.student.row_version,
                context=self.context, action='admin.session.revoke',
            )
            await sync_to_async(write_snapshot)(message.public_id, '本次回答未能正常生成，请重试。')
            async for item in stream:
                values.append(item)
            return ''.join(values)
        body = async_to_sync(consume)()
        assert 'event: session-ended' in body
        assert '本次回答未能正常生成' not in body and 'event: done' not in body
        assert caches['lab_runtime'].get(f'agent-stream:{message.public_id}') is None

    def test_logout_and_controlled_absolute_and_idle_expiry_are_separate_boundaries(self) -> None:
        _session, _message, snapshot, store = self.prepare()
        assert login_valid(self.student.pk, snapshot)
        assert not login_valid(self.student.pk, {**snapshot, 'absolute_expires_at': 1})
        store.set_expiry(-1)
        store.save()
        assert not login_valid(self.student.pk, snapshot)  # controlled idle expiry
        store.set_expiry(3600)
        store.save()
        assert login_valid(self.student.pk, snapshot)
        store.delete()
        assert not login_valid(self.student.pk, snapshot)  # server-side logout

    def test_revoke_during_generation_stops_snapshot_and_persistence(self) -> None:
        session, message, _snapshot, _store = self.prepare()

        def complete(**kwargs: Any) -> Any:
            revoke_all_sessions(user=self.student, expected_version=self.student.row_version,
                                context=self.context, action='admin.session.revoke')
            kwargs['on_delta']('旧登录迟到正文')
            raise AssertionError('must stop at the authorization boundary')
        with patch('apps.agents.services.ApprovedModelGateway.complete', side_effect=complete):
            assert process_agent_message(message_id=message.public_id, trace_id='r17') == message
        assert not AgentMessage.objects.filter(session=session, role='ASSISTANT').exists()
        assert caches['lab_runtime'].get(f'agent-stream:{message.public_id}') is None

    def test_legacy_job_without_originating_login_is_not_regenerated(self) -> None:
        session = create_agent_session(actor=self.student, course_id=self.course.public_id,
                                       mode='KNOWLEDGE_QA', context=self.context)
        message = AgentMessage.objects.create(session=session, role='USER', body='legacy request',
                                               body_digest='a' * 64, trace_id='legacy')
        with patch('apps.agents.services.ApprovedModelGateway.complete') as model:
            assert process_agent_message(message_id=message.public_id, trace_id='legacy') == message
            model.assert_not_called()
        assert not message.replies.exists()

    def test_old_idempotency_key_cannot_replay_old_login_message_body(self) -> None:
        from apps.agents.views import _idempotent
        from apps.core.idempotency import StoredResponse

        _session, _message, _snapshot, store = self.prepare()
        request = SimpleNamespace(user=self.student, session=store, portal='USER',
            method='POST', path='/agent-session/message', idempotency_key='same-browser-key')
        first = _idempotent(request, payload={'body': 'old-login'},
            operation=lambda: StoredResponse(202, {'data': 'old-login'}, {}))
        assert first.data['data'] == 'old-login'
        store.cycle_key()
        fresh = _idempotent(request, payload={'body': 'new-login'},
            operation=lambda: StoredResponse(202, {'data': 'new-login'}, {}))
        assert fresh.data['data'] == 'new-login'
        replay = _idempotent(request, payload={'body': 'new-login'},
            operation=lambda: self.fail('same-login retry must replay'))
        assert replay['X-Idempotent-Replayed'] == 'true'

    def test_long_chinese_messages_are_complete_json_pages_with_metadata_and_no_loss(self) -> None:
        session, first, _snapshot, _store = self.prepare()
        expected = [first.public_id]
        for index in range(36):
            message = AgentMessage.objects.create(session=session, role='ASSISTANT',
                body=f'{index}:' + '中文排序证据与来源。' * 800, body_digest='a' * 64,
                status='COMPLETE', trace_id='r17-pages')
            expected.append(message.public_id)
            RetrievalTrace.objects.create(session=session, message=message, query_digest='a' * 64,
                scope_snapshot={'web_sources': [{'title': '真实来源', 'snippet': '原文' * 200}],
                                'research_diagnostics': [
                                    {'operation': 'READ', 'status': 'SUCCEEDED'},
                                ]},
                trace_id='r17-pages')
        rows = []
        cursor = ''
        pages = 0
        while True:
            request = SimpleNamespace(user=self.student, query_params={'cursor': cursor})
            response = UserAgentMessagesView().get(request, session.public_id)
            response.accepted_renderer = __import__('rest_framework.renderers', fromlist=[
                'JSONRenderer']).JSONRenderer()
            response.accepted_media_type = 'application/json'
            response.renderer_context = {}
            response.render()
            body = json.loads(response.content)
            assert len(response.content) < 206127
            rows.extend(body['data'])
            page = body['meta']['pagination']
            pages += 1
            if pages == 1:
                # Concurrently arriving replies are picked up on the next poll,
                # never shifting the snapshot's page boundaries.
                AgentMessage.objects.create(session=session, role='ASSISTANT', body='new-arrival',
                                            body_digest='b' * 64, trace_id='later')
            if not page['has_more']:
                break
            cursor = page['next_cursor']
        assert pages > 1 and [row['public_id'] for row in rows] == expected
        assert rows[-1]['body'].endswith('中文排序证据与来源。' * 800)
        assert rows[-1]['web_sources'][0]['title'] == '真实来源'
        assert rows[-1]['research_diagnostics']['steps'][0]['status'] == 'SUCCEEDED'

    def test_cursor_and_messages_are_account_course_and_login_scoped(self) -> None:
        session, message, _snapshot, _store = self.prepare()
        for _ in range(25):
            AgentMessage.objects.create(session=session, role='USER', body='history',
                                        body_digest='a' * 64, trace_id='old')
        cursor = message_page(actor=self.student, session_id=session.public_id)['pagination'][
            'next_cursor']
        assert cursor
        with pytest.raises(ResourceNotFound):
            message_page(actor=self.teacher, session_id=session.public_id, cursor=cursor)
        with pytest.raises(StateConflict):
            message_page(actor=self.student, session_id=session.public_id, cursor=cursor + 'x')
        other = create_agent_session(actor=self.student, course_id=self.course.public_id,
            task_id=self.task.public_id, mode='CODE_ASSIST', context=self.context)
        with pytest.raises(StateConflict):
            message_page(actor=self.student, session_id=other.public_id, cursor=cursor)
        type(self.enrollment).objects.filter(pk=self.enrollment.pk).update(status='DROPPED')
        with pytest.raises(ResourceNotFound):
            message_page(actor=self.student, session_id=session.public_id)
        type(self.enrollment).objects.filter(pk=self.enrollment.pk).update(status='ACTIVE')
        type(self.student).objects.filter(pk=self.student.pk).update(
            last_login_at=timezone.now() + timedelta(seconds=1),
        )
        self.student.refresh_from_db()
        with pytest.raises(StateConflict):
            message_page(actor=self.student, session_id=session.public_id, cursor=cursor)
        assert not message_page(actor=self.student, session_id=session.public_id)['rows']
        assert AgentMessage.objects.filter(pk=message.pk).exists()
