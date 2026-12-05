from types import SimpleNamespace
from unittest.mock import Mock, patch

from asgiref.sync import async_to_sync
from django.test import SimpleTestCase, TestCase

from apps.agents.adapters import ApprovedModelGateway
from apps.agents.models import AgentMessage
from apps.agents.services import create_agent_session, enqueue_agent_message
from apps.agents.streaming import message_events, read_snapshot, write_snapshot
from apps.agents.views import UserAgentMessageStreamView
from apps.core.errors import ResourceNotFound, StateConflict

from . import test_agents as fixtures


class AgentStreamingTests(TestCase):
    setUp = fixtures.AgentSafetyTests.setUp

    def prepare(self):
        session = create_agent_session(
            actor=self.student, course_id=self.course.public_id,
            mode="KNOWLEDGE_QA", context=self.context,
        )
        source = enqueue_agent_message(
            actor=self.student, session_id=session.public_id, body="解释栈", context=self.context,
        )
        return session, source

    def test_snapshots_are_private_and_final_database_message_takes_precedence(self):
        session, source = self.prepare()
        write_snapshot(source.public_id, "部分回答")
        args = {"session_id": session.public_id, "message_id": source.public_id}
        assert read_snapshot(actor=self.student, **args) == ("部分回答", False)
        with self.assertRaises(ResourceNotFound):
            read_snapshot(actor=self.teacher, **args)
        with self.assertRaises(ResourceNotFound):
            UserAgentMessageStreamView().get(
                SimpleNamespace(user=self.student), session.public_id, "another-message",
            )
        AgentMessage.objects.create(
            session=session, reply_to=source, role="ASSISTANT", body="完整回答",
            body_digest="a" * 64, status="COMPLETE", trace_id="stream-test",
        )
        assert read_snapshot(actor=self.student, **args) == ("完整回答", True)

    def test_pending_reply_prevents_concurrent_send_and_revoked_scope_stops_stream(self):
        session, source = self.prepare()
        with self.assertRaises(StateConflict):
            enqueue_agent_message(
                actor=self.student, session_id=session.public_id, body="重复发送",
                context=self.context,
            )
        type(self.enrollment).objects.filter(pk=self.enrollment.pk).update(status="DROPPED")
        write_snapshot(source.public_id, "不应继续发送")
        assert read_snapshot(actor=self.student, session_id=session.public_id,
                             message_id=source.public_id) == ("", True)


class StreamTransportTests(SimpleTestCase):
    def test_sse_sends_partial_text_before_final_and_does_not_simulate_tokens(self):
        async def consume():
            stream = message_events(actor=None, session_id="s", message_id="m")
            values = []
            async for value in stream:
                values.append(value)
            return values

        with patch("apps.agents.streaming.read_snapshot", side_effect=[
            ("首段", False), ("首段和末段", True),
        ]):
            events = async_to_sync(consume)()
        assert "首段" in events[1] and "末段" not in events[1]
        assert "首段和末段" in events[3]
        assert events[-1].startswith("event: done")

    def test_provider_chunks_are_forwarded_as_generated_and_reasoning_is_omitted(self):
        chunks = [SimpleNamespace(content="栈", usage_metadata=None),
                  SimpleNamespace(content=[{"type": "reasoning", "text": "不显示"},
                                           {"type": "text", "text": "是后进先出。"}],
                                  usage_metadata={"output_tokens": 8})]
        received = []

        def generate(*_args):
            yield chunks[0]
            assert received == ["栈"]
            yield chunks[1]

        model = Mock()
        model.bind.return_value.stream.side_effect = generate
        with patch("apps.agents.rubric_agent.structured_chat_model", return_value=model):
            reply = ApprovedModelGateway._chat(
                SimpleNamespace(model_name="approved", max_tokens=2048), "KNOWLEDGE_QA",
                "解释栈", [], 2048, received.append, [],
            )
        assert reply.body == "栈是后进先出。" and reply.token_count == 8
        assert received == ["栈", "是后进先出。"]
