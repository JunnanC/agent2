"""Isolated database and controlled model regression; no production AI or runtime."""

from collections.abc import Sequence
from datetime import timedelta
from typing import Any
from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone

from apps.agents.lab_agent import AnswerExplanation
from apps.experiments.models import AssessmentSession, TaskPublication

from . import test_direct_experiment as fixtures
from .helpers import create_enrollment
from .test_r12_generation import arithmetic_draft, review_for


class R14PrivacyTests(TestCase):
    setUp = fixtures.TestDirectExperiment.setUp
    _login = fixtures.TestDirectExperiment._login
    make_publication = fixtures.TestDirectExperiment.make_publication

    def test_direct_api_page_state_and_cross_user_release_matrix(self) -> None:
        publication = self.make_publication()
        task = publication.tasks.get()
        question = publication.chapter_snapshots.get().task_snapshots.get()
        paper = f"/api/v2/tasks/{task.public_id}/assessment"
        path = f"/api/v2/tasks/{task.public_id}/questions/{question.public_id}/ai-explanation"
        other = create_enrollment(self.course, suffix="r14-other")
        other_client, other_headers = self._login("USER", other.student.email)
        session, _ = AssessmentSession.objects.get_or_create(task=task)
        with patch("apps.experiments.assessment_explanations.structured_lab_response") as model:
            # Even a cached answer from a previous release cannot bypass the state gate.
            cache.set(
                f"assessment-ai-explanation:v3:{task.public_id}:{question.public_id}:question:",
                {"reason": "private cached answer"},
            )
            for submitted, extension in [(False, False), (True, False), (False, True)]:
                AssessmentSession.objects.filter(pk=session.pk).update(
                    submitted_at=timezone.now() if submitted else None,
                )
                if extension:
                    type(task).objects.filter(pk=task.pk).update(
                        effective_deadline=timezone.now() + timedelta(days=3),
                    )
                response = self.student_client.post(
                    path, HTTP_IDEMPOTENCY_KEY="r14-privacy", **self.student_headers
                )
                assert response.status_code == 409
                data = self.student_client.get(paper, **self.student_headers).json()["data"]
                assert not data["questions"][0]["ai_explanation_available"]
                assert "correct_option_ids" not in str(data)
                assert "Release explanation" not in str(data)
            model.assert_not_called()
            assert other_client.get(paper, **other_headers).status_code == 404
            assert (
                other_client.post(
                    path, HTTP_IDEMPOTENCY_KEY="r14-other", **other_headers
                ).status_code
                == 404
            )
            assert (
                self.teacher.post(
                    path, HTTP_IDEMPOTENCY_KEY="r14-teacher", **self.teacher_headers
                ).status_code
                == 403
            )
            TaskPublication.objects.filter(pk=publication.pk).update(
                grades_published_at=timezone.now(),
            )
            cache.clear()
            model.return_value = AnswerExplanation(
                reason="Released explanation", next_step="Review"
            )
            assert (
                self.student_client.post(
                    path, HTTP_IDEMPOTENCY_KEY="r14-privacy", **self.student_headers
                ).status_code
                == 200
            )
            data = self.student_client.get(paper, **self.student_headers).json()["data"]
            assert data["questions"][0]["ai_explanation_available"]
            assert data["questions"][0]["correct_option_ids"] == ["a"]
            assert (
                other_client.post(
                    path, HTTP_IDEMPOTENCY_KEY="r14-other", **other_headers
                ).status_code
                == 404
            )
            # Revocation and a resumed edit must gate even previously cached AI output.
            TaskPublication.objects.filter(pk=publication.pk).update(grades_published_at=None)
            before = model.call_count
            assert (
                self.student_client.post(
                    path, HTTP_IDEMPOTENCY_KEY="r14-privacy", **self.student_headers
                ).status_code
                == 409
            )
            assert model.call_count == before

    def test_programming_private_input_is_not_read_before_release(self) -> None:
        publication = self.make_publication(program=True)
        task = publication.tasks.get()
        question = publication.chapter_snapshots.get().task_snapshots.get()
        path = f"/api/v2/tasks/{task.public_id}/questions/{question.public_id}/ai-explanation"
        with (
            patch("apps.experiments.assessment_explanations.structured_lab_response") as model,
            patch("apps.experiments.assessment_explanations._read_source") as storage,
        ):
            assert (
                self.student_client.post(
                    path, HTTP_IDEMPOTENCY_KEY="r14-privacy", **self.student_headers
                ).status_code
                == 409
            )
        model.assert_not_called()
        storage.assert_not_called()


class R14ContractTests(TestCase):
    setUp = fixtures.TestDirectExperiment.setUp
    _login = fixtures.TestDirectExperiment._login

    def request(
        self,
        purpose: str,
        answers: list[list[int]],
        *,
        history: Sequence[str] = (),
        existing: Sequence[dict[str, Any]] = (),
        count: int | None = None,
    ) -> tuple[Any, Any]:
        draft = arithmetic_draft(answers)
        payload = {
            "purpose": purpose,
            "programming_count": 0,
            "history": list(history),
            "existing_questions": list(existing),
        }
        if count is not None:
            payload["choice_count"] = count
        with (
            patch("apps.agents.lab_agent.structured_lab_response", return_value=draft) as model,
            patch(
                "apps.experiments.draft_semantics.structured_lab_response",
                return_value=review_for(draft, answers),
            ),
        ):
            response = self.teacher.post(
                self.course_url + "/experiment-designs/suggest",
                payload,
                content_type="application/json",
                HTTP_IDEMPOTENCY_KEY="r14-generation",
                **self.teacher_headers,
            )
        return response, model

    def test_natural_quantity_wins_over_default_and_explicit_ui_five(self) -> None:
        for count in [None, 5, 4]:
            response, model = self.request(
                "明确追加4道多选题，每题4个选项，每题答案为AB。",
                [[0, 1]] * 4,
                count=count,
                existing=[{"title": "old"}] * 4,
            )
            assert response.status_code == 200, response.content
            assert len(response.json()["data"]["questions"]) == 4
            assert response.json()["data"]["application_mode"] == "append"
            assert model.call_args.kwargs["data"]["generation_contract"]["choice_count"] == 4

    def test_update_projects_global_rule_and_retains_other_question_positions(self) -> None:
        existing = [
            {
                "task_type": "MULTIPLE_CHOICE",
                "title": f"old-{i}",
                "options": [{"id": str(n), "text": str(n)} for n in range(4)],
            }
            for i in range(4)
        ]
        response, model = self.request(
            "明确将第2题改为AD，其他第1、3、4题保持完全不变。",
            [[0, 3]],
            history=["每题答案为AB。"],
            existing=existing,
            count=4,
        )
        assert response.status_code == 200, response.content
        data = response.json()["data"]
        assert data["application_mode"] == "update" and data["target_index"] == 1
        assert len(data["questions"]) == 1
        assert data["questions"][0]["correct_option_ids"] == ["0", "3"]
        assert model.call_args.kwargs["data"]["existing_questions"] == [existing[1]]

    def test_replace_discards_obsolete_sets_and_keeps_complete_new_set(self) -> None:
        response, _ = self.request(
            "明确覆盖替换当前全部题目为4道多选题，每题4个选项，每题答案为ABCD。",
            [[0, 1, 2, 3]] * 4,
            history=["第2题正确答案为AC。"],
            existing=[{"title": "old"}] * 4,
            count=5,
        )
        assert response.status_code == 200, response.content
        assert response.json()["data"]["application_mode"] == "replace"
        assert len(response.json()["data"]["questions"]) == 4

    def test_both_negated_example_orders_allow_valid_candidate(self) -> None:
        for prompt in [
            "每题正确答案为A、C，不要在学生指导中写正确答案为A、B。",
            "不要在学生指导中写正确答案为A、B，实际每题正确答案为A、C。",
        ]:
            response, _ = self.request(prompt, [[0, 2]], count=1)
            assert response.status_code == 200, response.content

    def test_wrong_option_clause_and_topic_change_do_not_change_the_answer_rule(self) -> None:
        response, _ = self.request(
            "覆盖全部题目为4道多选题，所有题正确答案均A、B，C、D错误。主题改为整数。",
            [[0, 1]] * 4,
            history=["每题答案为AC。"],
            count=5,
        )
        assert response.status_code == 200, response.content

    def test_latest_explicit_set_overrides_history_without_erasing_quantity(self) -> None:
        response, _ = self.request(
            "实际每题正确答案为AC。",
            [[0, 2]],
            history=["每题至少2个正确答案，每题答案为AB。"],
            count=1,
        )
        assert response.status_code == 200, response.content

    def test_conflicts_and_over_limit_rejected_before_model(self) -> None:
        for prompt, existing in [
            ("第1题恰好2个正确答案，同时第1题至少3个正确答案。", []),
            ("明确追加4道多选题。", [{"title": "old"}] * 48),
        ]:
            response, model = self.request(prompt, [[0, 1]] * 4, existing=existing, count=4)
            assert response.status_code == 409
            model.assert_not_called()
