"""R10 full-prompt API regressions; isolated DB and controlled complete drafts."""

import json
import os
from pathlib import Path
from unittest.mock import patch

import pytest
from django.test import TestCase

from apps.agents.lab_agent import LabDraft
from apps.experiments.draft_constraints import answer_constraints, constraint_errors
from apps.experiments.tests import test_direct_experiment as fixtures

PURPOSE = ('回归R8：明确生成4道 MULTIPLE_CHOICE 多选题，每题4个选项、至少2个正确答案。'
           '为验证完整集合，本次4题均A、B正确，C、D错误。每题保留完整教师答案集合和解析。')


def draft(answers, revision):
    return LabDraft.model_validate({
        'guidance': '完成练习并记录观察。', 'report_requirements': '',
        'questions': [{'task_type': 'MULTIPLE_CHOICE', 'title': f'题{i}-{revision}',
                       'description': f'完整题干{i}-{revision}',
                       'options': [f'完整选项{n}-{revision}' for n in range(4)],
                       'correct_indices': indices, 'explanation': f'私有解析{i}-{revision}'}
                      for i, indices in enumerate(answers, 1)],
    })


@pytest.mark.parametrize('purpose', [
    '每题保留完整教师答案集合和解析。', '保留正确答案及私有解析。',
    '保留正确选项。', '答案集合需要完整保存。', PURPOSE,
])
def test_preservation_is_not_a_new_answer_set(purpose):
    assert not answer_constraints(purpose)[1]
    assert not constraint_errors(draft([[0, 1]] * 4, 'first'), purpose)


@pytest.mark.parametrize('purpose', [
    '每题正确答案为G。', '每题正确选项是未知。', '每题答案集合：待定。',
    '每题答案为未知。', '第1至4题答案为AB。',
])
def test_malformed_explicit_constraints_still_fail(purpose):
    assert constraint_errors(draft([[0, 1]] * 4, 'first'), purpose)


class R10ConstraintApiTests(TestCase):
    setUp = fixtures.TestDirectExperiment.setUp
    _login = fixtures.TestDirectExperiment._login

    def submit(self, outputs):
        with patch('apps.agents.lab_agent.structured_lab_response', side_effect=outputs) as model:
            response = self.teacher.post(self.course_url + '/experiment-designs/suggest', {
                'purpose': PURPOSE, 'choice_count': 4, 'programming_count': 0,
            }, content_type='application/json', HTTP_IDEMPOTENCY_KEY='r10-full-prompt',
                **self.teacher_headers)
        if directory := os.environ.get('R10_EVIDENCE_DIR'):
            Path(directory, self._testMethodName + '-response.json').write_text(json.dumps({
                'purpose': PURPOSE, 'http_status': response.status_code,
                'response': response.json(), 'model_calls': model.call_count,
                'controlled_drafts': [item.model_dump() for item in outputs],
            }, ensure_ascii=False, indent=2), encoding='utf8')
        return response, model

    def check_complete(self, response, revision):
        assert response.status_code == 200, response.content
        questions = response.json()['data']['questions']
        assert len(questions) == 4
        for i, question in enumerate(questions, 1):
            assert question['task_type'] == 'MULTIPLE_CHOICE'
            assert question['title'] == f'题{i}-{revision}'
            assert question['description'] == f'完整题干{i}-{revision}'
            assert [option['text'] for option in question['options']] == [
                f'完整选项{n}-{revision}' for n in range(4)]
            assert question['correct_option_ids'] == ['0', '1']
            assert question['explanation'] == f'私有解析{i}-{revision}'

    def test_full_original_accepts_all_four_ab(self):
        response, model = self.submit([draft([[0, 1]] * 4, 'first')])
        self.check_complete(response, 'first')
        assert model.call_count == 1

    def test_any_abd_regenerates_the_entire_draft(self):
        response, model = self.submit([
            draft([[0, 1]] * 3 + [[0, 1, 3]], 'first'), draft([[0, 1]] * 4, 'new')])
        self.check_complete(response, 'new')
        assert model.call_count == 2

    def test_persistently_invalid_abd_rejected_after_generation(self):
        invalid = draft([[0, 1]] * 3 + [[0, 1, 3]], 'first')
        response, model = self.submit([invalid, invalid])
        assert response.status_code == 409, response.content
        assert response.json()['error']['code'] == 'STATE_CONFLICT'
        assert model.call_count == 2


@pytest.fixture(autouse=True)
def isolated_legacy_semantic_review():
    # These legacy tests use artificial stems to isolate constraints/privacy.
    # R12 tests separately exercise the real semantic gate with explicit reviews.
    with patch('apps.experiments.design_views.semantic_errors', return_value=[]):
        yield
