"""Regressions from independent PR100 requests, with controlled model transport."""

import json
from unittest.mock import patch

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.http import QueryDict

from apps.experiments.design_views import DraftPurposeSerializer, _draft_intent
from apps.experiments.draft_constraints import resolve_answer_constraints
from apps.experiments.draft_semantics import (
    regeneration_errors,
    semantic_errors,
    sorting_explanation_errors,
)

from .test_r12_generation import arithmetic_draft, review_for
from .test_r14_postdeploy import R14ContractTests

LOCAL_UPDATES = [
    "明确只更正第2题为A、D正确，B、C错误，其余第1题和第3至50题完全不变；返回第2题完整新题。",
    "只更新第2题为A、D正确，B、C错误，其他题保持不变。仅重新生成第2题完整题干、四个选项、正确集合与解析，Python整数加法主题。",
]


def test_valid_unchanged_questions_do_not_fail_regeneration() -> None:
    draft = arithmetic_draft([[0, 1], [0, 2], [1, 3], [0, 1, 2]])
    assert not regeneration_errors(draft, draft.model_copy(deep=True))
    patched = draft.model_copy(deep=True)
    patched.questions[1].correct_indices = [0, 3]
    assert regeneration_errors(draft, patched)


def test_correct_set_cannot_override_a_false_explanation_claim() -> None:
    draft = arithmetic_draft([[0, 1]])
    review = review_for(draft, [[0, 1]])
    review.questions[0].explanation_claims[0].supported = False
    with patch('apps.experiments.draft_semantics.structured_lab_response', return_value=review):
        assert semantic_errors(draft)


def test_original_accepted_g1_false_causes_are_rejected_even_if_model_misses_them() -> None:
    from pathlib import Path

    from apps.agents.lab_agent import DraftChoice

    fixture = json.loads(
        (Path(__file__).parent / 'fixtures/r16-accepted-g1.json').read_text('utf-8'))
    for index in [1, 2]:
        row = fixture['questions'][index]
        question = DraftChoice(
            **{key: row[key] for key in ['task_type', 'title', 'description', 'explanation']},
            options=[o['text'] for o in row['options']],
            correct_indices=[int(i) for i in row['correct_option_ids']],
        )
        assert sorting_explanation_errors(question, python=True)
        if index == 1:
            question.explanation = question.explanation.replace(
                '第二次排序会破坏分数次序', '第二次排序使分数成为主键，改变班级的优先级')
        else:
            question.explanation = 'reverse=True保持等键相对顺序，并使排序方向变为降序。'
        assert not sorting_explanation_errors(question, python=True)
        if index == 2:
            question.explanation = 'C错误：reverse=True实现方式是对比较结果取反的说法不正确。'
            assert not sorting_explanation_errors(question, python=True)


@pytest.mark.parametrize("purpose", LOCAL_UPDATES)
def test_original_local_update_scope(purpose: str) -> None:
    assert _draft_intent(purpose, {})["mode"] == "update"
    rules, errors = resolve_answer_constraints([], purpose)
    assert not errors
    assert rules[0].questions == {2}
    assert rules[0].value == {0, 3}


@pytest.mark.parametrize("items", [[], [{"title": "existing", "task_type": "MULTIPLE_CHOICE"}]])
def test_multipart_actual_json_list_contract(items: list[dict[str, str]]) -> None:
    wire = QueryDict("", mutable=True)
    wire.update({"purpose": "生成整数加法题", "existing_questions": json.dumps(items),
                 "context": json.dumps({"history": ["旧要求"], "existing_titles": ["existing"]})})
    serializer = DraftPurposeSerializer(data=wire)
    assert serializer.is_valid(), serializer.errors
    assert serializer.validated_data["existing_questions"] == items
    assert serializer.validated_data["history"] == ["旧要求"]
    assert serializer.validated_data["existing_titles"] == ["existing"]


@pytest.mark.parametrize("value", ["{}", '"[]"', "[1]", "broken"])
def test_multipart_invalid_json_list_still_rejected(value: str) -> None:
    wire = QueryDict("", mutable=True)
    wire.update({"purpose": "生成整数加法题", "existing_questions": value})
    assert not DraftPurposeSerializer(data=wire).is_valid()


class R16GenerationRequests(R14ContractTests):
    def test_real_multipart_upload_wire_contract_reaches_generation(self) -> None:
        from .test_direct_experiment import word_file

        draft = arithmetic_draft([[0, 1]])
        with (
            patch('apps.agents.lab_agent.structured_lab_response', return_value=draft),
            patch('apps.experiments.draft_semantics.structured_lab_response',
                  return_value=review_for(draft, [[0, 1]])),
        ):
            response = self.teacher.post(
                self.course_url + '/experiment-designs/suggest',
                {'purpose': '追加1题多选题，每题4个选项，正确答案均为AB。',
                 'choice_count': '1', 'programming_count': '0', 'existing_questions': '[]',
                 'context': '{"history": [], "existing_titles": []}',
                 'file': SimpleUploadedFile('source.docx', word_file(),
                        content_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document')},
                HTTP_IDEMPOTENCY_KEY='r16-upload', **self.teacher_headers,
            )
        assert response.status_code == 200, response.content
        assert len(response.json()['data']['questions']) == 1

    def test_fifty_local_updates_both_original_wordings(self) -> None:
        existing = [{"title": f"old-{i}", "task_type": "MULTIPLE_CHOICE",
                     "options": [{"id": str(j), "text": str(j)} for j in range(4)]}
                    for i in range(50)]
        for purpose in LOCAL_UPDATES:
            response, model = self.request(purpose, [[0, 3]], count=4, existing=existing)
            assert response.status_code == 200, response.content
            data = response.json()["data"]
            assert data["application_mode"] == "update" and data["target_index"] == 1
            assert len(data["questions"]) == 1
            contract = model.call_args.kwargs["data"]["generation_contract"]
            assert contract["existing_question_count"] == 50
            assert contract["choice_count"] == 1

    def test_explicit_mixed_total_conflict_before_model(self) -> None:
        for purpose in ["明确总共生成4道题，包括选择题和编程题。",
                        "总共恰好4道题，包含选择题和编程题。不得生成5道。"]:
            with patch("apps.agents.lab_agent.structured_lab_response") as model:
                response = self.teacher.post(
                    self.course_url + "/experiment-designs/suggest",
                    {"purpose": purpose, "language": "python", "choice_count": 4,
                     "programming_count": 1}, content_type="application/json",
                    HTTP_IDEMPOTENCY_KEY="r16-mixed-conflict",
                    **self.teacher_headers,
                )
            assert response.status_code == 409, response.content
            model.assert_not_called()
