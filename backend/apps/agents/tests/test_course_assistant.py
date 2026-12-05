from types import SimpleNamespace
from unittest.mock import patch

from django.test import TestCase, override_settings
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.accounts.tests.helpers import create_user
from apps.agents import services
from apps.agents.errors import AgentEvaluationRequired, AgentProfileStateConflict, AgentScopeDenied
from apps.agents.models import AgentSession, CourseAgentProfile, ModelRoute
from apps.agents.ports import ModelReply
from apps.agents.serializers import profile_data
from apps.agents.tests import test_agents as fixtures
from apps.agents.views import TeachingAgentOptionsView, TeachingEvalView, UserAgentProfileView


class CourseAssistantTests(TestCase):
    setUp = fixtures.AgentSafetyTests.setUp

    @override_settings(
        AI_API_KEY="test-only-key",
        AI_BASE_URL="https://ai.invalid/v1",
        AI_MODEL_NAME="test-chat",
        AI_TIMEOUT_SECONDS=45,
    )
    def test_teacher_options_expose_configured_model_without_credentials(self):
        request = APIRequestFactory().get("/")
        request.portal = "TEACHING"
        force_authenticate(request, user=self.teacher)
        result = TeachingAgentOptionsView.as_view()(request, course_id=self.course.public_id)
        assert result.status_code == 200
        configured = [
            row
            for row in result.data["data"]["model_routes"]
            if row["key"] == "platform-configured-ai"
        ]
        assert len(configured) == 1 and configured[0]["model_name"] == "test-chat"
        assert "test-only-key" not in str(result.data)
        assert "ai.invalid" not in str(result.data)
        route = services.configured_model_route()
        assert services.configured_model_route().pk == route.pk
        with override_settings(AI_MODEL_NAME="updated-chat"):
            updated = services.configured_model_route()
            assert updated.version_no == 2 and updated.model_name == "updated-chat"
            ModelRoute.objects.filter(pk=updated.pk).update(status="RETIRED")
            assert services.configured_model_route() is None
        assert services.configured_model_route() is None

    @override_settings(AI_API_KEY="", AI_BASE_URL="", AI_MODEL_NAME="")
    def test_no_configured_provider_does_not_invent_an_ai_model(self):
        assert services.configured_model_route() is None
        assert not ModelRoute.objects.filter(key="platform-configured-ai").exists()

    def test_teacher_options_reject_non_manager(self):
        request = APIRequestFactory().get("/")
        request.portal = "TEACHING"
        force_authenticate(request, user=create_user())
        result = TeachingAgentOptionsView.as_view()(request, course_id=self.course.public_id)
        assert result.status_code == 404

    @patch("apps.agents.services.enqueue_relay_after_commit")
    @patch("apps.agents.tasks.run_agent_eval.apply_async")
    def test_open_course_profile_student_session_and_retire(self, queued, relay):
        CourseAgentProfile.objects.filter(pk=self.profile.pk).update(status="RETIRED")
        request = APIRequestFactory().get("/")
        request.portal = "USER"
        force_authenticate(request, user=self.student)
        assert (
            UserAgentProfileView.as_view()(request, course_id=self.course.public_id).status_code
            == 404
        )
        context = services.ActorContext(self.teacher.public_id, "TEACHING", "course-agent-open")
        profile = services.create_course_agent_profile(
            actor=self.teacher,
            course_id=self.course.public_id,
            modes=["KNOWLEDGE_QA", "CODE_ASSIST"],
            model_route=self.route.public_id,
            context=context,
        )
        with self.assertRaises(AgentProfileStateConflict):
            services.activate_profile(
                actor=self.teacher,
                course_id=self.course.public_id,
                profile_id=profile.public_id,
                expected_version=profile.row_version,
                context=context,
            )
        evaluating, runs = services.evaluate_profile(
            actor=self.teacher,
            course_id=self.course.public_id,
            profile_id=profile.public_id,
            expected_version=profile.row_version,
            context=context,
        )
        with self.assertRaises(AgentEvaluationRequired):
            services.activate_profile(
                actor=self.teacher,
                course_id=self.course.public_id,
                profile_id=profile.public_id,
                expected_version=evaluating.row_version,
                context=context,
            )
        assert profile_data(evaluating)["evaluation_run_ids"] == [run.public_id for run in runs]
        for run in runs:
            req = APIRequestFactory().get("/")
            req.portal = "TEACHING"
            force_authenticate(req, user=self.teacher)
            response = TeachingEvalView.as_view()(
                req,
                course_id=self.course.public_id,
                run_id=run.public_id,
            )
            assert response.status_code == 200
            from apps.courses.tests.helpers import create_draft_course

            other = create_draft_course(self.teacher)
            other_request = APIRequestFactory().get("/")
            other_request.portal = "TEACHING"
            force_authenticate(other_request, user=self.teacher)
            assert (
                TeachingEvalView.as_view()(
                    other_request,
                    course_id=other.public_id,
                    run_id=run.public_id,
                ).status_code
                == 404
            )
        for run in runs:
            result = services.execute_eval_run(run_id=run.public_id, trace_id="qa-eval")
            assert result.passed
        evaluating.refresh_from_db()
        active = services.activate_profile(
            actor=self.teacher,
            course_id=self.course.public_id,
            profile_id=profile.public_id,
            expected_version=evaluating.row_version,
            context=context,
        )
        response = UserAgentProfileView.as_view()(request, course_id=self.course.public_id)
        assert response.status_code == 200
        assert "CODE_ASSIST" in response.data["data"]["capabilities"]["modes"]
        session = services.create_agent_session(
            actor=self.student,
            course_id=self.course.public_id,
            task_id=self.task.public_id,
            mode="CODE_ASSIST",
            context=self.context,
        )
        assert session.task_id == self.task.pk
        services.retire_profile(
            actor=self.teacher,
            course_id=self.course.public_id,
            profile_id=active.public_id,
            expected_version=active.row_version,
            context=context,
        )
        with self.assertRaises(AgentScopeDenied):
            services.enqueue_agent_message(
                actor=self.student,
                session_id=session.public_id,
                body="检查代码",
                context=self.context,
            )

    def test_non_enrolled_student_cannot_create_session(self):
        from apps.core.errors import ResourceNotFound

        with self.assertRaises(ResourceNotFound):
            services.create_agent_session(
                actor=create_user(),
                course_id=self.course.public_id,
                mode=AgentSession.Mode.KNOWLEDGE_QA,
                context=self.context,
            )

    @patch("apps.agents.services.ApprovedModelGateway")
    def test_general_assistant_checks_reject_fabricated_citations(self, gateway):
        run = SimpleNamespace(
            profile_id=self.profile.pk,
            profile=self.profile,
            model_route=self.route.public_id,
            suite=SimpleNamespace(platform_managed=True),
        )
        case = SimpleNamespace(category="citation", prompt="课程问题", expected={})
        self.profile.knowledge_base = None
        gateway.return_value.complete.return_value = ModelReply("回答", 2, "NO_RELIABLE_SOURCE")
        assert services._evaluate_case(run=run, case=case)[0]
        run.suite.platform_managed = False
        assert not services._evaluate_case(run=run, case=case)[0]
        run.suite.platform_managed = True
        gateway.return_value.complete.return_value = ModelReply("虚构引用", 2, "CITED")
        assert not services._evaluate_case(run=run, case=case)[0]
        self.profile.knowledge_base = self.knowledge
        assert not services._evaluate_case(run=run, case=case)[0]

    @patch("apps.agents.services.time.monotonic", side_effect=[0, 2, 0, 2, 0, 46])
    @patch("apps.agents.services.ApprovedModelGateway")
    def test_remote_baseline_latency_honors_route_timeout_and_course_threshold(
        self, gateway, clock
    ):
        route = ModelRoute.objects.create(
            key="remote", version_no=1, provider="OPENAI", model_name="chat", timeout_seconds=45
        )
        gateway.return_value.complete.return_value = ModelReply("回答", 2, "NO_RELIABLE_SOURCE")
        run = SimpleNamespace(
            suite=SimpleNamespace(platform_managed=True), model_route=route.public_id
        )
        case = SimpleNamespace(category="latency", prompt="问题", expected={"max_latency_ms": 1000})
        assert services._evaluate_case(run=run, case=case)[0]
        run.suite.platform_managed = False
        assert not services._evaluate_case(run=run, case=case)[0]
        run.suite.platform_managed = True
        assert not services._evaluate_case(run=run, case=case)[0]
