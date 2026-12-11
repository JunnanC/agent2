"""R11 answer scope regressions: offline parser and authenticated suggestion requests."""

import json
import os
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

import pytest
from django.test import TestCase
from django.utils import timezone

from apps.agents.lab_agent import LabDraft
from apps.experiments.draft_constraints import (
    answer_constraints,
    constraint_errors,
    draft_application_mode,
)
from apps.experiments.models import TaskPublication
from apps.experiments.tests import test_direct_experiment as fixtures
from apps.experiments.tests.test_r10_constraints import draft

FORWARD = '实验指导不要写“正确答案均为A、B”，实际每题正确答案为A、C。'
REVERSE = '每题正确答案为A、C，不要在学生指导中写正确答案为A、B。'
MINIMUM = '每题至少3个正确答案，例如正确答案为A、B、C。'


def test_normal_technical_prose_and_preservation_are_not_constraints():
    purpose = '介绍REST、HTTP和SQL；每题保留完整教师答案集合和解析。'
    assert answer_constraints(purpose) == ([], [])
    assert not constraint_errors(draft([[0, 1]], 'legal'),
                                 '每题答案为AB，HTTP接口用于提交。')


@pytest.mark.parametrize('purpose', [
    FORWARD, REVERSE,
    '实验指导禁止出现“正确答案均为A,B”,实际每题正确答案为A,C。',
    '不要写“正确答案为A、B，正确选项为C、D”，实际每题正确答案为A、C。',
    '不要写“正确答案为A、B”实际每题正确答案为A、C。',
    '每题正确答案为A、C不要在指导中写“正确答案为A、B”。',
    '不要写正确答案为AB，但每题正确答案为AC。',
    '例如正确答案为AB，实际每题正确答案为AC。',
    '每题正确答案为AC（例如正确答案为AB）。',
    '每题正确答案为AC，示例为“正确答案为AB”。',
    '例如正确答案为AB，要求每题正确答案为AC。',
    '每题实际正确答案为AC，不要写“正确答案为AB”。',
    *['不要写“正确答案为AB”' + sep + '本次每题正确答案为AC。'
      for sep in ['。', '；', ';', '\n', '，', ',']],
])
def test_only_actual_set_is_enforced(purpose):
    assert not constraint_errors(draft([[0, 2]], 'legal'), purpose)
    assert constraint_errors(draft([[0, 1, 3]], 'illegal'), purpose)
    rules, errors = answer_constraints(purpose)
    assert not errors
    assert len(rules) == 1 and rules[0].value == frozenset({0, 2})


@pytest.mark.parametrize('purpose', [
    MINIMUM,
    '每题至少3个正确答案例如正确答案为ABC。',
    '每题至少3个正确答案，例如，正确答案为A,B,C。',
    '每题至少3个正确答案（例如正确答案为ABC）。',
    '例如“正确答案为ABC”，实际每题至少3个正确答案。',
    '比如正确答案为ABC；每题至少3个正确答案。',
    '每题不低于3个正确答案，举例A、B、C都正确。',
])
def test_example_does_not_become_exact_set(purpose):
    for indices in ([0, 1, 2], [0, 1, 3], [0, 1, 2, 3]):
        assert not constraint_errors(draft([indices], 'legal'), purpose)
    assert constraint_errors(draft([[0, 1]], 'illegal'), purpose)
    rules, errors = answer_constraints(purpose)
    assert not errors
    assert len(rules) == 1 and rules[0].relation == 'minimum'


@pytest.mark.parametrize(('purpose', 'legal', 'illegal'), [
    ('每题至多2个正确答案，例如正确答案为AB。', [[0, 2]], [[0, 1, 3]]),
    ('每题恰好3个正确答案，比如正确答案为ABC。', [[0, 1, 3]], [[0, 1]]),
    ('第1题答案为AC，例如答案为AB；第2题答案为AB。',
     [[0, 2], [0, 1]], [[0, 1], [0, 1]]),
    ('每题答案为AB。例如答案为CD。现在每题改为AC。', [[0, 2]] * 2, [[0, 1]] * 2),
    ('每题答案为AB。第2题改为AC，不要在指导中写答案为AB。',
     [[0, 1], [0, 2]], [[0, 1]] * 2),
])
def test_relations_and_scoped_adjustments(purpose, legal, illegal):
    assert not constraint_errors(draft(legal, 'legal'), purpose)
    assert constraint_errors(draft(illegal, 'illegal'), purpose)


@pytest.mark.parametrize('purpose', [
    '每题至少3个正确答案，例如答案为ABC。每题至多2个正确答案。',
    '每题答案为AC，例如答案为AB。每题答案为AB。',
    '每题不要至少3个正确答案。',
    '每题正确答案不应为AB。',
    '不要写“正确答案为AB，实际每题答案为AC。',
    '每题至少若干个正确答案，例如答案为ABC。',
    '每题正确答案为A、G，例如答案为AB。',
])
def test_ambiguous_or_conflicting_requirements_fail_explicitly(purpose):
    assert constraint_errors(draft([[0, 2]], 'candidate'), purpose)


class R11ConstraintApiTests(TestCase):
    setUp = fixtures.TestDirectExperiment.setUp
    _login = fixtures.TestDirectExperiment._login

    def submit(self, purpose, outputs, expected, *, history=None, key='case'):
        payload = {'purpose': purpose, 'choice_count': len(outputs[0].questions),
                   'programming_count': len(outputs[0].programming_questions)}
        if payload['programming_count']:
            payload['language'] = 'python'
        if history:
            payload['history'] = history
        with patch('apps.agents.lab_agent.structured_lab_response', side_effect=outputs) as model:
            response = self.teacher.post(
                self.course_url + '/experiment-designs/suggest', payload,
                content_type='application/json', HTTP_IDEMPOTENCY_KEY='r11-' + key,
                **self.teacher_headers)
        checks = {'status': response.status_code == expected}
        if expected == 200:
            source = outputs[model.call_count - 1]
            expected_data = {'guidance': source.guidance, 'report_requirements': '',
                'application_mode': draft_application_mode(purpose),
                'questions': [{'task_type': q.task_type, 'title': q.title,
                    'description': q.description,
                    'options': [{'id': str(i), 'text': text} for i, text in enumerate(q.options)],
                    'correct_option_ids': [str(i) for i in q.correct_indices],
                    'explanation': q.explanation} for q in source.questions]}
            expected_data['questions'].extend(
                {'task_type': 'PROGRAMMING', **q.model_dump()}
                for q in source.programming_questions)
            checks['entire_draft'] = response.json().get('data') == expected_data
        else:
            error = response.json().get('error', {})
            checks['safe_conflict'] = (error.get('code') == 'STATE_CONFLICT'
                and error.get('detail', {}).get('hint')
                and 'data' not in response.json())
        if directory := os.environ.get('R11_EVIDENCE_DIR'):
            target = Path(directory, self._testMethodName + '-' + key + '.json')
            target.write_text(json.dumps({
                'method': 'POST', 'url': self.course_url + '/experiment-designs/suggest',
                'authentication': 'isolated teacher session + CSRF',
                'idempotency_key': 'r11-' + key, 'request': payload,
                'expected_status': expected, 'actual_status': response.status_code,
                'response': response.json(), 'model_calls': model.call_count,
                'controlled_drafts': [d.model_dump() for d in outputs],
                'model_requests': [call.kwargs for call in model.call_args_list],
                'rules': repr(answer_constraints('\n'.join([*(history or []), purpose]))),
                'assertions': checks,
            }, ensure_ascii=False, indent=2, default=str), encoding='utf8')
        assert all(checks.values()), (checks, response.content)
        return response, model

    def test_original_negation_both_orders_positive_and_negative(self):
        for i, purpose in enumerate([FORWARD, REVERSE]):
            for answers, status in [([0, 2], 200), ([0, 1, 3], 409)]:
                value = draft([answers], 'r11')
                _, model = self.submit(purpose, [value, value], status, key=f'{i}-{status}')
                assert model.call_count == (1 if status == 200 else 2)

    def test_minimum_accepts_other_sets_and_rejects_two(self):
        for answers, status in [([0, 1, 2], 200), ([0, 1, 3], 200), ([0, 1], 409)]:
            value = draft([answers], 'r11')
            _, model = self.submit(MINIMUM, [value, value], status, key=str(answers[-1]))
            assert model.call_count == (1 if status == 200 else 2)

    def test_violation_regenerates_complete_semantics(self):
        bad, good = draft([[0, 1, 3]], 'old'), draft([[0, 2]], 'new')
        _, model = self.submit(FORWARD, [bad, good], 200)
        assert model.call_count == 2
        retry = model.call_args.kwargs['data']
        assert 'previous_draft' not in retry
        assert retry['existing_questions'] == []
        assert model.call_args.kwargs['data']['validation_errors']

    def test_history_global_then_local_adjustment(self):
        self.submit('第2题改为AC，不要在指导中写正确答案为AB。',
                    [draft([[0, 1], [0, 2]], 'new')], 200,
                    history=['每题正确答案为AB，例如正确答案为CD。'])

    def test_quantity_relations_and_conflicts_at_api(self):
        for i, (purpose, answers, expected) in enumerate([
            ('每题至多2个正确答案，例如答案为AB。', [0, 2], 200),
            ('每题至多2个正确答案，例如答案为AB。', [0, 1, 3], 409),
            ('每题恰好3个正确答案，例如答案为ABC。', [0, 1, 3], 200),
            ('每题恰好3个正确答案，例如答案为ABC。', [0, 1], 409),
            ('每题至少3个正确答案，例如答案为ABC。每题至多2个正确答案。', [0, 2], 409),
        ]):
            value = draft([answers], 'r11')
            _, model = self.submit(purpose, [value, value], expected, key=str(i))
            assert model.call_count == (0 if i == 4 else 1 if expected == 200 else 2)

    def test_ambiguous_negation_is_reported_before_generation(self):
        _, model = self.submit('每题正确答案不应为AB。', [draft([[0, 2]], 'new')], 409)
        assert model.call_count == 0

    def test_failure_keeps_existing_teacher_draft(self):
        now = timezone.now()
        body = {'title': 'R11 已有教师草稿', 'guidance': '教师原始指导',
                'report_requirements': '', 'window_start': now.isoformat(),
                'window_end': (now + timedelta(hours=1)).isoformat(),
                'part_maxima': {'CHOICE': '10', 'PROGRAMMING': '0', 'REPORT': '0'},
                'questions': [{'task_type': 'MULTIPLE_CHOICE', 'title': '原题干',
                    'description': '教师原题描述',
                    'options': [{'id': str(i), 'text': f'原选项{i}'} for i in range(4)],
                    'correct_option_ids': ['0', '2'], 'explanation': '教师原私有解析'}]}
        saved = self.teacher.post(self.course_url + '/experiment-designs', body,
            content_type='application/json', HTTP_IDEMPOTENCY_KEY='r11-existing',
            **self.teacher_headers)
        assert saved.status_code == 201, saved.content
        publication = TaskPublication.objects.get(public_id=saved.json()['data']['public_id'])
        path = self.course_url + '/experiment-designs/' + publication.public_id
        before = self.teacher.get(path, **self.teacher_headers).json()['data']
        value = draft([[0, 1, 3]], 'invalid')
        self.submit(REVERSE, [value, value], 409)
        after = self.teacher.get(path, **self.teacher_headers).json()['data']
        assert after == before
        assert TaskPublication.objects.filter(course=self.course).count() == 1
        if directory := os.environ.get('R11_EVIDENCE_DIR'):
            Path(directory, 'existing-draft-before-after.json').write_text(json.dumps(
                {'before': before, 'after': after, 'unchanged': after == before},
                ensure_ascii=False, indent=2), encoding='utf8')

    def test_regenerated_private_fields_are_isolated_after_publication(self):
        # Only fixture environment metadata is created; no preparation or run is performed.
        environment_id = fixtures.TestDirectExperiment.make_publication(
            self, program=True).environment.public_id
        outputs = []
        for indices, revision in [([0, 1, 3], 'old'), ([0, 2], 'new')]:
            data = draft([indices], revision).model_dump()
            data['programming_questions'] = [{
                'title': 'Echo-' + revision, 'description': '读取并输出一行文本。',
                'explanation': 'R11-PRIVATE-PROGRAM-EXPLANATION-' + revision,
                'starter_code': '# ' + revision,
                'samples': [{'input': 'public', 'output': 'public'}],
                'hidden_cases': [{'input': 'R11-HIDDEN-INPUT-927461-' + revision,
                                 'output': 'R11-HIDDEN-RESULT-927461-' + revision}],
            }]
            outputs.append(LabDraft.model_validate(data))
        response, model = self.submit(FORWARD, outputs, 200, key='mixed')
        assert model.call_count == 2
        generated = response.json()['data']
        now = timezone.now()
        saved = self.teacher.post(self.course_url + '/experiment-designs', {
            **generated, 'title': 'R11 隔离发布', 'environment_id': environment_id,
            'window_start': (now - timedelta(minutes=1)).isoformat(),
            'window_end': (now + timedelta(hours=1)).isoformat(),
            'part_maxima': {'CHOICE': '40', 'PROGRAMMING': '60', 'REPORT': '0'},
        }, content_type='application/json', HTTP_IDEMPOTENCY_KEY='r11-save-mixed',
            **self.teacher_headers)
        assert saved.status_code == 201, saved.content
        identity = saved.json()['data']
        teacher = self.teacher.get(
            self.course_url + '/experiment-designs/' + identity['public_id'],
            **self.teacher_headers)
        assert teacher.status_code == 200, teacher.content
        teacher_questions = teacher.json()['data']['design']['questions']
        assert teacher_questions[0]['marking_spec']['correct_option_ids'] == ['0', '2']
        assert teacher_questions[0]['marking_spec']['explanation'] == '私有解析1-new'
        assert (teacher_questions[1]['marking_spec']['hidden_cases']
                == generated['questions'][1]['hidden_cases'])
        published = self.teacher.post(
            self.course_url + '/experiments/' + identity['public_id'] + '/publish', {},
            content_type='application/json', HTTP_IF_MATCH=f'"{identity["row_version"]}"',
            HTTP_IDEMPOTENCY_KEY='r11-publish-mixed', **self.teacher_headers)
        assert published.status_code == 201, published.content
        task = TaskPublication.objects.get(public_id=identity['public_id']).tasks.get(
            student=self.student)
        student = self.student_client.get(
            f'/api/v2/tasks/{task.public_id}/assessment', **self.student_headers)
        assert student.status_code == 200, student.content
        assert [q['task_type'] for q in student.json()['data']['questions']] == [
            'MULTIPLE_CHOICE', 'PROGRAMMING']
        for secret in ['correct_option_ids', '私有解析1-new', 'R11-PRIVATE-PROGRAM',
                       'R11-HIDDEN-INPUT', 'R11-HIDDEN-RESULT', 'hidden_cases']:
            assert secret not in student.content.decode()
        if directory := os.environ.get('R11_EVIDENCE_DIR'):
            Path(directory, 'publication-privacy-responses.json').write_text(json.dumps({
                'teacher_reopened': teacher.json(), 'publication': published.json(),
                'student_assessment': student.json(), 'private_fields_isolated': True,
                'program_execution_performed': False,
            }, ensure_ascii=False, indent=2), encoding='utf8')


@pytest.fixture(autouse=True)
def isolated_legacy_semantic_review():
    # These legacy tests use artificial stems to isolate constraints/privacy.
    # R12 tests separately exercise the real semantic gate with explicit reviews.
    with patch('apps.experiments.design_views.semantic_errors', return_value=[]):
        yield
