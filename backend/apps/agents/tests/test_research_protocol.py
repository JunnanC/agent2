from types import SimpleNamespace
from unittest.mock import Mock

from django.test import SimpleTestCase

from apps.agents.course_research import CourseResearch
from apps.agents.ports import RetrievalCandidate
from apps.agents.research_answer import research_answer
from apps.agents.web_pages import WebPage
from apps.agents.web_search import SearchUnavailable


class ResearchProtocolTests(SimpleTestCase):
    def answer(self, research, outputs, prompt="Python sorted stability"):
        planner = Mock()
        planner.invoke.return_value = SimpleNamespace(
            tool_calls=[], content='<｜｜DSML｜｜ invoke name="read_web_page">',
            usage_metadata={"input_tokens": 10, "output_tokens": 10},
        )
        planner_base = Mock()
        planner_base.bind_tools.return_value = planner
        final = Mock()
        final.stream.side_effect = [iter(SimpleNamespace(
            content=part, usage_metadata={"input_tokens": 10, "output_tokens": 10},
        ) for part in chunks) for chunks in outputs]
        model = Mock()
        model.bind.side_effect = lambda **kwargs: (
            planner_base if kwargs["max_tokens"] <= 256 else final
        )
        received = []
        reply = research_answer(
            model=model, model_name="approved", max_tokens=2048, timeout=30,
            mode="KNOWLEDGE_QA", prompt=prompt, context=[],
            research=research, on_delta=received.append, history=[],
        )
        return reply, received, final

    def research(self):
        url = "https://docs.python.org/3/howto/sorting.html"
        return CourseResearch(
            search=Mock(return_value=[RetrievalCandidate("web:bing:1", "Sorting HOWTO",
                                                        "Search snippet", 0, url=url)]),
            read=Mock(return_value=WebPage(url, "Sorting HOWTO",
                                         "Sorts are guaranteed to be stable.")),
        )

    def test_missing_structured_calls_execute_real_bounded_search_and_read(self):
        research = self.research()
        reply, received, _ = self.answer(research, [["Python 排序保证稳定。[1]"]])
        research.search.assert_called_once_with("Python sorted stability", limit=3)
        research.read.assert_called_once_with("https://docs.python.org/3/howto/sorting.html")
        assert [call["status"] for call in research.calls] == ["SUCCEEDED", "SUCCEEDED"]
        assert research.summary()["status"] == "FOUND"
        assert research.sources()[0]["snippet"] == "Sorts are guaranteed to be stable."
        assert received == [reply.body] and "DSML" not in reply.body

    def test_protocol_split_across_chunks_and_late_in_answer_is_never_emitted(self):
        research = self.research()
        reply, received, final = self.answer(research, [
            ["普通说明。" * 30, "<｜｜DS",
             'ML｜｜ calls><｜｜DSML｜｜ invoke name="read_web_page">'],
            ["Python 的排序是稳定的，相同键值保留输入顺序。[1]"],
        ])
        assert final.stream.call_count == 2
        assert received == [reply.body] and "DSML" not in "".join(received)

    def test_explicit_student_url_can_be_read_without_a_working_search_provider(self):
        research = self.research()
        url = "https://docs.python.org/3/howto/sorting.html"
        reply, received, _ = self.answer(research, [["Python 排序保证稳定。[1]"]],
                                         prompt=f"请读取官方文档（{url}），解释排序稳定性。")
        research.search.assert_not_called()
        research.read.assert_called_once_with(url)
        assert research.sources()[0]["url"] == url
        assert research.summary()['search_status'] == 'NOT_ATTEMPTED'
        assert research.summary()['provider'] == 'DIRECT_URL'
        assert research.summary()['read_status'] == 'SUCCEEDED'
        assert research.calls == [{"name": "read_web_page", "status": "SUCCEEDED",
                                   "source_id": "web:1"}]
        assert received == [reply.body]

    def test_persistent_protocol_output_returns_safe_failure_without_faking_evidence(self):
        research = CourseResearch(search=Mock(side_effect=SearchUnavailable("BING", "HTTP_401")))
        reply, received, _ = self.answer(research, [
            ['<function_calls><invoke name="search_web">private payload'],
            ["<｜｜DSML｜｜ calls>private payload"],
        ])
        assert reply.body == "本次回答未能正常生成，请重试。"
        assert received == [reply.body] and reply.citation_status == "NO_RELIABLE_SOURCE"
        assert research.summary()["error_code"] == "HTTP_401"
        assert research.calls == [{"name": "search_web", "status": "FAILED",
                                   "error_code": "HTTP_401", "provider": "BING"}]
        assert research.sources() == []
