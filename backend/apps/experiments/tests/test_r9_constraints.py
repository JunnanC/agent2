"""Django Test Client with isolated SQLite and controlled model responses."""

from unittest.mock import patch

import pytest
from django.test import TestCase

from apps.agents.lab_agent import LabDraft
from apps.experiments.draft_constraints import constraint_errors
from apps.experiments.tests import test_direct_experiment as fixtures


def draft(indices):
    return LabDraft.model_validate({'guidance': '选择所有正确说法，记录观察过程。',
        'report_requirements': '',
        'questions': [{'task_type': 'MULTIPLE_CHOICE', 'title': '排序练习',
                       'description': '选择全部正确说法。',
                       'options': ['选项一', '选项二', '选项三', '选项四'],
                       'correct_indices': indices, 'explanation': '教师私有解析。'}]})


def test_answer_constraints_distinguish_relations_scope_and_adjustments():
    assert not constraint_errors(draft([0, 1, 2]), '每题至少3个正确答案')
    assert constraint_errors(draft([0, 1]), '每题至少3个正确答案')
    assert constraint_errors(draft([0, 1, 2]), '每题至多2个正确答案')
    assert constraint_errors(draft([0, 1]), '每题恰好3个正确答案')
    assert not constraint_errors(draft([0, 2]), '不要写正确答案均为AB。本次正确选项为A、C。')
    assert not constraint_errors(draft([0, 2]), '不要写正确答案均为AB，本次正确选项为A、C。')
    assert not constraint_errors(draft([0, 2]), '答案均为A、B。更正为A、C。')
    assert constraint_errors(draft([0, 2]), '答案为A、B。答案为A、C。')
    two = LabDraft.model_validate({
        'guidance': '完成题目并记录过程。', 'report_requirements': '',
        'questions': [
            {'task_type': 'MULTIPLE_CHOICE', 'title': f'题目{i}', 'description': '选择。',
             'options': ['甲', '乙', '丙'], 'correct_indices': answers,
             'explanation': '教师私有解析。'}
            for i, answers in ((1, [0, 2]), (2, [0, 1]))
        ],
    })
    assert not constraint_errors(two, '第1题正确答案为A、C。第2题正确答案为A、B。')
    assert constraint_errors(two, '正确答案为A、C。')
    assert constraint_errors(two, '每题至少3个且至多2个正确答案。')


class R9ConstraintApiTests(TestCase):
    _login = fixtures.TestDirectExperiment._login
    setUp = fixtures.TestDirectExperiment.setUp

    def post_case(self, purpose, outputs, **extra):
        with patch('apps.agents.lab_agent.structured_lab_response', side_effect=outputs) as model:
            response = self.teacher.post(self.course_url + '/experiment-designs/suggest',
                {'purpose': purpose, 'choice_count': 1, 'programming_count': 0, **extra},
                content_type='application/json', HTTP_IDEMPOTENCY_KEY='r9-' + purpose[:20],
                **self.teacher_headers)
        return response, model

    def test_r8_wording(self):
        response, model = self.post_case(
            '明确生成1道MULTIPLE_CHOICE多选题，每题4选项、至少2正确。本次均A、B正确，C、D错误。',
            [draft([0, 1, 3]), draft([0, 1, 3])])
        assert response.status_code == 409, response.content
        assert model.call_count == 2

    def test_minimum_three(self):
        response, model = self.post_case('生成1道多选题，每题4个选项、至少3个正确答案。',
                                         [draft([0, 1]), draft([0, 1])])
        assert response.status_code == 409, response.content
        assert model.call_count == 2

    def test_negated_example(self):
        response, model = self.post_case('实验指导不要写“正确答案均为A、B”。本次正确选项为A、C。',
                                         [draft([0, 2]), draft([0, 2])])
        assert response.status_code == 200, response.content
        assert response.json()['data']['questions'][0]['correct_option_ids'] == ['0', '2']
        assert model.call_count == 1


@pytest.fixture(autouse=True)
def isolated_legacy_semantic_review():
    # These legacy tests use artificial stems to isolate constraints/privacy.
    # R12 tests separately exercise the real semantic gate with explicit reviews.
    with patch('apps.experiments.design_views.semantic_errors', return_value=[]):
        yield
