"""The product replaces redo with a new publication for selected students."""

from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from apps.experiments.models import TaskPublication

from . import test_direct_experiment as fixtures


class R16NewPublicationTests(TestCase):
    setUp = fixtures.TestDirectExperiment.setUp
    _login = fixtures.TestDirectExperiment._login
    make_publication = fixtures.TestDirectExperiment.make_publication

    def test_teacher_selects_student_again_without_reopening_original_task(self) -> None:
        first = self.make_publication(report_max='0')
        original = first.tasks.get()
        now = timezone.now()
        request = {
            'title': 'New independent assessment', 'guidance': 'New task',
            'questions': [{
                'task_type': 'SINGLE_CHOICE', 'title': '整数加法', 'description': '1+2等于多少？',
                'options': [{'id': 'a', 'text': '3'}, {'id': 'b', 'text': '4'}],
                'correct_option_ids': ['a'], 'explanation': '1+2等于3。',
            }],
            'part_maxima': {'CHOICE': '100', 'PROGRAMMING': '0', 'REPORT': '0'},
            'window_start': (now - timedelta(minutes=1)).isoformat(),
            'window_end': (now + timedelta(days=1)).isoformat(),
        }
        response = self.teacher.post(
            self.course_url + '/experiment-designs', request, content_type='application/json',
            HTTP_IDEMPOTENCY_KEY='r16-new-design', **self.teacher_headers,
        )
        assert response.status_code == 201, response.content
        second = response.json()['data']
        published = self.teacher.post(
            self.course_url + '/experiments/' + second['public_id'] + '/publish',
            {'selected_enrollment_ids': [self.enrollment.public_id]},
            content_type='application/json',
            HTTP_IF_MATCH=f'"{second["row_version"]}"',
            HTTP_IDEMPOTENCY_KEY='r16-new-publish', **self.teacher_headers,
        )
        assert published.status_code == 201, published.content
        replacement = TaskPublication.objects.get(public_id=second['public_id']).tasks.get()
        assert replacement.pk != original.pk and replacement.student_id == original.student_id
        original.refresh_from_db()
        assert original.publication_id == first.pk
        assert not replacement.submitted_at
