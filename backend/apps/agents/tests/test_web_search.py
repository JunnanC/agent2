from unittest.mock import Mock, patch

import httpx
from django.test import SimpleTestCase, TestCase, override_settings

from apps.accounts.services import record_login
from apps.agents.models import AgentMessage, AgentSource, AgentSourceVersion
from apps.agents.ports import ModelReply, RetrievalCandidate
from apps.agents.selectors import messages_for_user
from apps.agents.serializers import message_data
from apps.agents.services import create_agent_session, enqueue_agent_message, process_agent_message
from apps.agents.streaming import read_snapshot, write_snapshot
from apps.agents.web_search import MAX_RESPONSE_BYTES, baidu_search

from . import test_agents as fixtures


@override_settings(BAIDU_SEARCH_API_KEY="")
class BaiduSearchTests(SimpleTestCase):
    def response(self, body: bytes):
        response = Mock(headers={"content-type": "text/html; charset=utf-8"})
        response.iter_bytes.return_value = [body]
        manager = Mock()
        manager.__enter__ = Mock(return_value=response)
        manager.__exit__ = Mock(return_value=False)
        return manager

    def test_parses_nested_results_and_omits_scripts_and_unsafe_links(self):
        html = '''<div class="result c-container"><h3><a href="https://example.edu/python">
        Python 语言</a></h3><div><span>Python 是一种程序设计语言，常用于教学和数据分析。</span>
        <script>evil()</script></div></div><div class="result"><h3>
        <a href="javascript:alert(1)">危险结果</a></h3>
        <p>不能把这个链接提供给学生使用。</p></div>'''
        with patch(
            "apps.agents.web_search.httpx.stream", return_value=self.response(html.encode()),
        ) as fetch:
            results = baidu_search("Python 是什么")
        assert len(results) == 1 and results[0].title == "Python 语言"
        assert results[0].url == "https://example.edu/python"
        assert "evil" not in results[0].snippet and "<" not in results[0].snippet
        assert fetch.call_args.kwargs["follow_redirects"] is False

    def test_network_error_and_oversized_page_produce_no_invented_results(self):
        with patch(
            "apps.agents.web_search.httpx.stream", side_effect=httpx.TimeoutException("slow"),
        ):
            assert baidu_search("Python") == []
        with patch(
            "apps.agents.web_search.httpx.stream",
            return_value=self.response(b"x" * (MAX_RESPONSE_BYTES + 1)),
        ):
            assert baidu_search("Python") == []

    @override_settings(BAIDU_SEARCH_API_KEY="test-baidu-credential")
    def test_official_search_request_and_reference_contract(self):
        import json

        manager = self.response(json.dumps({"references": [{
            "title": "Python 官方文档", "url": "https://docs.python.org/zh-cn/",
            "content": "Python 程序设计语言文档。", "type": "web",
        }]}).encode())
        manager.__enter__.return_value.headers = {"content-type": "application/json"}
        with patch("apps.agents.web_search.httpx.stream", return_value=manager) as request:
            rows = baidu_search("Python 是什么")
        assert rows[0].title == "Python 官方文档"
        assert request.call_args.args == (
            "POST", "https://qianfan.baidubce.com/v2/ai_search/web_search",
        )
        assert request.call_args.kwargs["headers"]["Authorization"] == (
            "Bearer test-baidu-credential"
        )
        assert request.call_args.kwargs["json"]["search_source"] == "baidu_search_v2"


class CourseSearchFlowTests(TestCase):
    setUp = fixtures.AgentSafetyTests.setUp

    def question(self):
        session = create_agent_session(
            actor=self.student, course_id=self.course.public_id,
            mode="KNOWLEDGE_QA", context=self.context,
        )
        source = enqueue_agent_message(
            actor=self.student, session_id=session.public_id,
            body="Python 是什么", context=self.context,
        )
        return session, source

    def test_empty_course_results_use_baidu_and_serialize_separate_web_sources(self):
        _, source = self.question()
        web = RetrievalCandidate("web:baidu:1", "Python 文档", "一种程序设计语言", 0,
                                 url="https://example.edu/python")
        with patch("apps.agents.services.baidu_search", return_value=[web]) as search, patch(
            "apps.agents.services.ApprovedModelGateway.complete",
            return_value=ModelReply("根据百度搜索，Python 是程序设计语言。[1]", 20, "CITED"),
        ) as gateway:
            answer = process_agent_message(message_id=source.public_id, trace_id="search")
        search.assert_called_once_with(source.body)
        assert gateway.call_args.kwargs["context"] == [web]
        data = message_data(answer)
        assert data["citations"] == []
        assert data["web_sources"][0]["url"] == web.url
        assert data["web_search"]["status"] == "FOUND"
        assert answer.retrieval_traces.get().filtered_count == 0

    def test_authorized_course_hit_does_not_search_and_search_failure_remains_answerable(self):
        source = AgentSource.objects.create(
            course=self.course, knowledge_base=self.knowledge, title="课程讲义",
            source_type="STATIC", status="ACTIVE",
        )
        version = AgentSourceVersion.objects.create(
            source=source, version_no=1, digest_sha256="a" * 64, status="INDEXED",
        )
        _, question = self.question()
        candidate = RetrievalCandidate(version.public_id, source.title, "课程中的 Python 讲义", 1)
        with (
            patch(
                "apps.agents.services.KeywordKnowledgeRetriever.search", return_value=[candidate],
            ),
            patch("apps.agents.services.source_text", return_value=candidate.snippet),
            patch("apps.agents.services.baidu_search") as search,
        ):
            answer = process_agent_message(message_id=question.public_id, trace_id="local")
        search.assert_not_called()
        assert message_data(answer)["citations"][0]["title"] == "课程讲义"
        assert message_data(answer)["web_search"] is None
        _, question = self.question()
        with patch("apps.agents.services.baidu_search", return_value=[]):
            answer = process_agent_message(message_id=question.public_id, trace_id="no-source")
        assert answer.status == "COMPLETE"
        assert message_data(answer)["web_search"]["status"] == "NO_RESULTS"

    def test_relogin_clears_history_pending_replies_and_old_streams(self):
        session, old = self.question()
        write_snapshot(old.public_id, "旧回复")
        assert messages_for_user(actor=self.student, session_id=session.public_id).count() == 1
        self.student = record_login(self.student, expected_version=self.student.row_version)
        assert not messages_for_user(actor=self.student, session_id=session.public_id).exists()
        assert read_snapshot(actor=self.student, session_id=session.public_id,
                             message_id=old.public_id) == ("", True)
        with patch("apps.agents.services.baidu_search") as search:
            process_agent_message(message_id=old.public_id, trace_id="old-job")
        search.assert_not_called()
        fresh = enqueue_agent_message(
            actor=self.student, session_id=session.public_id, body="新问题", context=self.context,
        )
        with patch("apps.agents.services.baidu_search", return_value=[]), patch(
            "apps.agents.services.ApprovedModelGateway.complete",
            return_value=ModelReply("新回复", 4, "NO_RELIABLE_SOURCE"),
        ) as gateway:
            process_agent_message(message_id=fresh.public_id, trace_id="new-job")
        assert gateway.call_args.kwargs["history"] == []
        assert list(messages_for_user(actor=self.student, session_id=session.public_id)
                    .values_list("body", flat=True)) == ["新问题", "新回复"]

    def test_relogin_during_generation_does_not_publish_the_old_reply(self):
        session, source = self.question()

        def finish(**kwargs):
            record_login(self.student, expected_version=self.student.row_version)
            return ModelReply("不能恢复的旧回复", 4, "NO_RELIABLE_SOURCE")

        with patch("apps.agents.services.baidu_search", return_value=[]), patch(
            "apps.agents.services.ApprovedModelGateway.complete", side_effect=finish,
        ):
            process_agent_message(message_id=source.public_id, trace_id="login-race")
        assert not AgentMessage.objects.filter(reply_to=source).exists()
        assert not messages_for_user(actor=self.student, session_id=session.public_id).exists()
