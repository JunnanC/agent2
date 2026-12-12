"""Current requirements, isolated DB and controlled candidates, never online proof."""

import json
from datetime import timedelta
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from apps.courses.tests.helpers import create_draft_course
from apps.experiments.draft_constraints import answer_constraints, constraint_errors
from apps.experiments.draft_semantics import semantic_errors
from apps.experiments.models import (
    AssessmentSession,
    PartRedo,
    TaskExtensionRequest,
    TaskPublication,
)

from . import test_direct_experiment as fixtures
from .helpers import create_enrollment
from .test_r12_generation import arithmetic_draft, candidate, review_for

EVIDENCE = json.loads((Path(__file__).parent / 'fixtures/r17-generation-evidence.json').read_text(
    encoding='utf8',
))


@pytest.mark.parametrize('name', ['g1-response', 'generation-append-omitted'])
def test_original_accepted_semantic_errors_survive_an_optimistic_model_review(name: Any) -> None:
    original = EVIDENCE[name]['response']['data']
    sample = {**original, 'questions': [q for q in original['questions']
                                       if q['task_type'] != 'PROGRAMMING']}
    draft = candidate(sample)
    truths = [q.correct_indices for q in draft.questions]
    with patch('apps.experiments.draft_semantics.structured_lab_response',
               return_value=review_for(draft, truths)):
        errors = semantic_errors(draft)
    assert errors
    assert draft.model_dump() == candidate(sample).model_dump()


def test_original_minimum_example_is_only_a_lower_bound() -> None:
    purpose = EVIDENCE['generation-historical-minimum-example']['request']['purpose']
    assert purpose == '每题至少3个正确答案，例如正确答案为A、B、C。'
    rules, errors = answer_constraints(purpose)
    assert not errors and [(r.relation, r.value) for r in rules] == [('minimum', 3)]
    for answers in [[0, 1, 2], [0, 1, 2, 3]]:
        assert not constraint_errors(arithmetic_draft([answers]), purpose)
    assert constraint_errors(arithmetic_draft([[0, 1]]), purpose)


def test_mandatory_teacher_answer_cannot_be_silently_replaced() -> None:
    case = EVIDENCE['generation-semantic-contradiction']
    purpose = case['request']['purpose']
    rules, errors = answer_constraints(purpose)
    assert not errors and rules[0].value == {0, 1}
    draft = candidate(case['response']['data'])
    assert constraint_errors(draft, purpose, rules=rules)


class R17PublicationTests(TestCase):
    setUp = fixtures.TestDirectExperiment.setUp
    _login = fixtures.TestDirectExperiment._login
    make_publication = fixtures.TestDirectExperiment.make_publication

    def test_original_minimum_example_accepts_three_and_four_true_options(self) -> None:
        original = EVIDENCE['generation-historical-minimum-example']['request']
        for correct in [[0, 1, 2], [0, 1, 2, 3]]:
            draft = arithmetic_draft([correct])
            with (
                patch('apps.agents.lab_agent.structured_lab_response', return_value=draft),
                patch('apps.experiments.draft_semantics.structured_lab_response',
                      return_value=review_for(draft, [correct])),
            ):
                result = self.teacher.post(self.course_url + '/experiment-designs/suggest',
                    original, content_type='application/json',
                    HTTP_IDEMPOTENCY_KEY=f'min-example-{len(correct)}', **self.teacher_headers)
            assert result.status_code == 200, result.content
            assert result.json()['data']['questions'][0]['correct_option_ids'] == [
                str(index) for index in correct
            ]

    def test_original_fixed_contradiction_is_not_accepted_with_a_replaced_key(self) -> None:
        case = EVIDENCE['generation-semantic-contradiction']
        draft = candidate(case['response']['data'])
        with patch('apps.agents.lab_agent.structured_lab_response', return_value=draft):
            result = self.teacher.post(self.course_url + '/experiment-designs/suggest',
                case['request'], content_type='application/json',
                HTTP_IDEMPOTENCY_KEY='fixed-contradiction', **self.teacher_headers)
        assert result.status_code == 409, result.content
        assert not TaskPublication.objects.filter(course=self.course).exists()

    def test_real_quantity_contradictions_are_rejected_before_model_calls(self) -> None:
        for index, purpose in enumerate([
            '生成1道多选题，每题恰好2个正确答案，同时至少3个正确答案。',
            '生成1道多选题，每题至少3个正确答案，至多2个正确答案。',
            '总共生成3道题，其中2道选择题和2道编程题。',
        ]):
            with patch('apps.agents.lab_agent.structured_lab_response') as model:
                result = self.teacher.post(self.course_url + '/experiment-designs/suggest',
                    {'purpose': purpose, 'choice_count': 1, 'programming_count': 0,
                     'language': 'python'}, content_type='application/json',
                    HTTP_IDEMPOTENCY_KEY=f'contradiction-{index}', **self.teacher_headers)
            assert result.status_code == 409, result.content
            model.assert_not_called()

    def draft(self, key: Any) -> Any:
        now = timezone.now()
        body = {
            'title': key, 'guidance': '逐项作答', 'questions': [{
                'task_type': 'SINGLE_CHOICE', 'title': '求和', 'description': '1+2=?',
                'options': [{'id': 'a', 'text': '3'}, {'id': 'b', 'text': '4'}],
                'correct_option_ids': ['a'], 'explanation': '1+2=3',
            }], 'part_maxima': {'CHOICE': '100', 'PROGRAMMING': '0', 'REPORT': '0'},
            'window_start': (now - timedelta(minutes=1)).isoformat(),
            'window_end': (now + timedelta(days=2)).isoformat(),
        }
        result = self.teacher.post(self.course_url + '/experiment-designs', body,
            content_type='application/json', HTTP_IDEMPOTENCY_KEY='draft-' + key,
            **self.teacher_headers)
        assert result.status_code == 201, result.content
        return result.json()['data']

    def publish(self, draft: Any, body: Any, key: Any,
                client: Any = None, headers: Any = None) -> Any:
        return (client or self.teacher).post(
            self.course_url + '/experiments/' + draft['public_id'] + '/publish', body,
            content_type='application/json', HTTP_IF_MATCH=f'"{draft["row_version"]}"',
            HTTP_IDEMPOTENCY_KEY=key, **(headers or self.teacher_headers),
        )

    def test_empty_is_rejected_omitted_is_all_active_and_retry_is_idempotent(self) -> None:
        other = create_enrollment(self.course, suffix='r17-publish-other')
        draft = self.draft('empty-vs-omitted')
        rejected = self.publish(draft, {'selected_enrollment_ids': []}, 'empty')
        assert rejected.status_code == 400
        publication = TaskPublication.objects.get(public_id=draft['public_id'])
        assert publication.status == 'DRAFT'
        assert not publication.tasks.exists() and not publication.audience.exists()
        sent = self.publish(draft, {}, 'all-active')
        assert sent.status_code == 201, sent.content
        assert set(publication.tasks.values_list('student_id', flat=True)) == {
            self.student.pk, other.student_id,
        }
        replay = self.publish(draft, {}, 'all-active')
        assert replay.status_code == 201 and replay['X-Idempotent-Replayed'] == 'true'
        assert self.publish(draft, {}, 'new-click').status_code == 409
        assert publication.tasks.count() == 2

    def test_invalid_duplicate_cross_course_and_unauthorized_selection(self) -> None:
        draft = self.draft('selection-boundaries')
        for index, selected in enumerate([
            [self.enrollment.public_id] * 2, ['missing-enrollment'],
            [create_enrollment(create_draft_course(self.owner, code='R17-CROSS'),
                               suffix='r17-cross').public_id],
        ]):
            result = self.publish(draft, {'selected_enrollment_ids': selected}, f'bad-{index}')
            assert result.status_code == 422, result.content
        denied = self.publish(draft, {'selected_enrollment_ids': [self.enrollment.public_id]},
                              'student-denied', self.student_client, self.student_headers)
        assert denied.status_code in {403, 404}
        assert not TaskPublication.objects.get(public_id=draft['public_id']).tasks.exists()

    def test_new_selected_publication_isolates_each_original_submission_state(self) -> None:
        create_enrollment(self.course, suffix='r17-not-selected')
        for state in ['NOT_SUBMITTED', 'SUBMITTED', 'GRADES_PUBLISHED']:
            first = self.draft('original-' + state)
            assert self.publish(first, {'selected_enrollment_ids': [self.enrollment.public_id]},
                                'first-' + state).status_code == 201
            publication = TaskPublication.objects.get(public_id=first['public_id'])
            original = publication.tasks.get()
            session = AssessmentSession.objects.create(
                task=original, submitted_at=None if state == 'NOT_SUBMITTED' else timezone.now(),
                submission_snapshot={} if state == 'NOT_SUBMITTED' else {'version': 1},
            )
            if state == 'GRADES_PUBLISHED':
                TaskPublication.objects.filter(pk=publication.pk).update(
                    grades_published_at=timezone.now(),
                )
            before = (original.effective_deadline, session.submitted_at,
                      session.submission_snapshot)
            second = self.draft('new-' + state)
            assert self.publish(second, {'selected_enrollment_ids': [self.enrollment.public_id]},
                                'second-' + state).status_code == 201
            new = TaskPublication.objects.get(public_id=second['public_id']).tasks.get()
            assert new.pk != original.pk and new.student_id == original.student_id
            assert not new.submitted_at
            assert not AssessmentSession.objects.filter(
                task=new, submitted_at__isnull=False,
            ).exists()
            original.refresh_from_db()
            session.refresh_from_db()
            assert (original.effective_deadline, session.submitted_at,
                    session.submission_snapshot) == before

    def test_retired_redo_routes_have_no_mutation_even_after_deadline(self) -> None:
        publication = self.make_publication(report_max='0')
        task = publication.tasks.get()
        AssessmentSession.objects.create(task=task, submitted_at=timezone.now())
        TaskPublication.objects.filter(pk=publication.pk).update(
            window_end=timezone.now() - timedelta(minutes=1),
        )
        for suffix, body in [
            (f'/tasks/{task.public_id}/assessment/parts', {
                'part': 'CHOICE', 'redo_until': (timezone.now() + timedelta(days=1)).isoformat(),
                'reason': 'retired',
            }),
            (f'/experiments/{publication.public_id}/retakes', {
                'selected_enrollment_ids': [self.enrollment.public_id],
                'window_start': timezone.now().isoformat(),
                'window_end': (timezone.now() + timedelta(days=1)).isoformat(),
            }),
        ]:
            response = self.teacher.post(self.course_url + suffix, body,
                content_type='application/json', HTTP_IDEMPOTENCY_KEY='retired-' + suffix,
                **self.teacher_headers)
            assert response.status_code == 409, response.content
            assert response.json()['error']['detail']['feature'] == 'redo_retired'
        assert not PartRedo.objects.filter(task=task).exists()
        assert not publication.retake_publications.exists()

    def test_duplicate_extension_keys_reasons_and_decision_release_the_slot(self) -> None:
        publication = self.make_publication(report_max='0')
        task = publication.tasks.get()
        original = task.effective_deadline
        path = f'/api/v2/tasks/{task.public_id}/extension-requests'
        body = {'requested_deadline': (original + timedelta(days=1)).isoformat(),
                'reason': '运行记录'}

        def send(key: Any, value: Any) -> Any:
            return self.student_client.post(path, value, content_type='application/json',
                HTTP_IDEMPOTENCY_KEY=key, **self.student_headers)
        created = send('extension-first', body)
        assert created.status_code == 201, created.content
        replay = send('extension-first', body)
        assert replay.status_code == 201 and replay.json()['data'] == created.json()['data']
        for key, value in [
            ('extension-new', body), ('extension-reason', {**body, 'reason': '新理由'}),
        ]:
            assert send(key, value).status_code == 409
        task.refresh_from_db()
        assert task.effective_deadline == original
        row = TaskExtensionRequest.objects.get(task=task)
        with pytest.raises(IntegrityError), transaction.atomic():
            TaskExtensionRequest.objects.create(task=task, requested_by=self.student,
                original_deadline=original, requested_deadline=original + timedelta(days=1),
                reason='bypass-service')
        for decision in ['REJECT', 'APPROVE']:
            url = self.course_url + f'/extension-requests/{row.public_id}/decide'
            result = self.teacher.post(url, {'decision': decision, 'reason': '已核实'},
                content_type='application/json', HTTP_IF_MATCH=f'"{row.row_version}"',
                HTTP_IDEMPOTENCY_KEY='decide-' + decision, **self.teacher_headers)
            assert result.status_code == 200, result.content
            assert self.teacher.post(url, {'decision': decision, 'reason': '重复'},
                content_type='application/json', HTTP_IF_MATCH=f'"{row.row_version}"',
                HTTP_IDEMPOTENCY_KEY='repeat-' + decision,
                **self.teacher_headers).status_code == 409
            task.refresh_from_db()
            assert task.effective_deadline == (original if decision == 'REJECT' else
                                               original + timedelta(days=1))
            if decision == 'REJECT':
                assert send('extension-after-rejection', body).status_code == 201
                row = TaskExtensionRequest.objects.get(task=task, status='PENDING')
        assert self.teacher.get(self.course_url + '/extension-requests?status=PENDING',
                                **self.teacher_headers).json()['data'] == []
        assert len(self.student_client.get(path.replace('extension-requests', 'extensions'),
                   **self.student_headers).json()['data']) == 2
