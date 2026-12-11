"""Business invariants checked against an isolated database and private idempotency records."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import timedelta
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from types import SimpleNamespace
from typing import Any

from django.apps import apps
from django.db import connection
from django.test import Client, TestCase
from django.utils import timezone

from apps.core.idempotency import PrincipalScope, StoredResponse, execute_idempotent
from apps.core.models import IdempotencyRecord
from apps.courses.tests.helpers import create_teacher
from apps.experiments.models import (
    AssessmentSection,
    AssessmentSession,
    ExperimentRetakeLink,
    ExperimentTask,
    PartRedo,
    SectionSubmission,
    TaskExtensionDecision,
    TaskExtensionRequest,
    TaskPublication,
)

from . import test_direct_experiment as fixtures
from . import test_r17_repairs as publication_fixtures


class FourCoreBugTests(TestCase):
    setUp = fixtures.TestDirectExperiment.setUp
    _login = fixtures.TestDirectExperiment._login
    make_publication = fixtures.TestDirectExperiment.make_publication
    draft = publication_fixtures.R17PublicationTests.draft
    publish = publication_fixtures.R17PublicationTests.publish

    def state(self) -> dict[str, list[dict[str, Any]]]:
        models = (TaskPublication, ExperimentTask, AssessmentSession, AssessmentSection,
                  SectionSubmission, PartRedo, ExperimentRetakeLink, TaskExtensionRequest,
                  TaskExtensionDecision)
        return {model._meta.label: list(model.objects.order_by('pk').values()) for model in models}

    def test_retired_writes_beat_old_success_and_preserve_state_and_history(self) -> None:
        publication = self.make_publication(report_max='0')
        task = publication.tasks.get()
        AssessmentSession.objects.create(task=task, submitted_at=timezone.now(),
                                         submission_snapshot={'version': 1})
        # Legal historical data is constructed only inside this rollback-only test DB.
        PartRedo.objects.create(task=task, part='CHOICE', granted_by=self.owner,
                                redo_until=timezone.now() - timedelta(days=1), reason='history')
        teacher2 = create_teacher(suffix='four-core-other')
        other, other_headers = self._login('TEACHING', teacher2.email)
        for suffix, payload in [
            (f'/tasks/{task.public_id}/assessment/parts', {
                'part': 'CHOICE', 'redo_until': (timezone.now() + timedelta(days=1)).isoformat(),
                'reason': 'valid legacy request',
            }),
            (f'/experiments/{publication.public_id}/retakes', {
                'selected_enrollment_ids': [self.enrollment.public_id],
                'window_start': timezone.now().isoformat(),
                'window_end': (timezone.now() + timedelta(days=1)).isoformat(),
            }),
        ]:
            endpoint = self.course_url + suffix
            execute_idempotent(
                principal=PrincipalScope(self.owner.public_id, 'SESSION', 'TEACHING'),
                method='POST', endpoint=endpoint, key='historical-success', payload=payload,
                operation=lambda: StoredResponse(200, {'data': {'editable': True}}, {}),
            )
            before = self.state()
            stored = list(IdempotencyRecord.objects.values())
            for key in ['historical-success', 'ordinary-retry', 'ordinary-retry']:
                response = self.teacher.post(endpoint, payload, content_type='application/json',
                    HTTP_IDEMPOTENCY_KEY=key, **self.teacher_headers)
                self.assertEqual(response.status_code, 409, response.content)
                self.assertEqual(response.json()['error']['detail'], {
                    'feature': 'redo_retired', 'replacement': 'new_publication',
                })
                self.assertNotIn('X-Idempotent-Replayed', response)
                self.assertEqual(before, self.state())
                self.assertEqual(stored, list(IdempotencyRecord.objects.values()))
            anonymous_headers = {'HTTP_X_PORTAL': 'TEACHING',
                                 'HTTP_X_PROXY_CONTEXT': 'ingress-v1',
                                 'REMOTE_ADDR': '127.0.0.1'}
            for client, headers in [(Client(), anonymous_headers),
                                    (self.student_client, self.student_headers),
                                    (other, other_headers)]:
                denied = client.post(endpoint, payload, content_type='application/json',
                                     HTTP_IDEMPOTENCY_KEY='historical-success', **headers)
                self.assertIn(denied.status_code, [401, 403, 404])
                self.assertNotContains(denied, 'redo_retired', status_code=denied.status_code)
                self.assertEqual(before, self.state())
        read = self.teacher.get(self.course_url + f'/tasks/{task.public_id}/assessment/parts',
                                **self.teacher_headers)
        self.assertEqual(read.status_code, 200, read.content)
        self.assertFalse(read.json()['data']['redo_available'])
        self.assertEqual(PartRedo.objects.filter(task=task).count(), 1)

    def test_failed_selection_has_no_business_side_effects_per_request(self) -> None:
        draft = self.draft('four-core-invalid-recipients')
        for ids in [[], [self.enrollment.public_id] * 2, ['not-an-enrollment']]:
            before = self.state()
            response = self.publish(draft, {'selected_enrollment_ids': ids}, 'invalid-' + str(ids))
            self.assertIn(response.status_code, [400, 422])
            self.assertEqual(before, self.state())

    def test_same_extension_key_different_body_conflicts_and_lists_match(self) -> None:
        publication = self.make_publication(report_max='0')
        task = publication.tasks.get()
        endpoint = f'/api/v2/tasks/{task.public_id}/extension-requests'
        body = {'requested_deadline': (task.effective_deadline + timedelta(days=1)).isoformat(),
                'reason': 'first request'}
        created = self.student_client.post(endpoint, body, content_type='application/json',
            HTTP_IDEMPOTENCY_KEY='extension-key', **self.student_headers)
        self.assertEqual(created.status_code, 201, created.content)
        before = self.state()
        conflict = self.student_client.post(endpoint, {**body, 'reason': 'changed'},
            content_type='application/json', HTTP_IDEMPOTENCY_KEY='extension-key',
            **self.student_headers)
        self.assertEqual(conflict.status_code, 422, conflict.content)
        self.assertEqual(conflict.json()['error']['code'], 'IDEMPOTENCY_KEY_REUSED')
        self.assertEqual(before, self.state())
        student = self.student_client.get(f'/api/v2/tasks/{task.public_id}/extensions',
                                          **self.student_headers).json()['data']
        teacher = self.teacher.get(self.course_url + '/extension-requests?status=PENDING',
                                    **self.teacher_headers).json()['data']
        self.assertEqual([r['public_id'] for r in student], [r['public_id'] for r in teacher])

    def test_sqlite_generated_slot_rejects_parallel_inserts(self) -> None:
        if connection.vendor != 'sqlite':
            self.skipTest('Controlled SQLite constraint test; real MySQL has its own tests')
        publication = self.make_publication(report_max='0')
        task = publication.tasks.get()
        sample = TaskExtensionRequest.objects.create(
            task=task, requested_by=self.student, original_deadline=task.effective_deadline,
            requested_deadline=task.effective_deadline + timedelta(days=1), reason='sample',
        )
        table = TaskExtensionRequest._meta.db_table
        with connection.cursor() as cursor:
            cursor.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=%s", [table])
            ddl = cursor.fetchone()[0]
            cursor.execute(f'PRAGMA table_info({table})')
            columns = [item[1] for item in cursor.fetchall() if item[1] != 'id']
            column_sql = ', '.join('"' + name + '"' for name in columns)
            cursor.execute(f'SELECT {column_sql} FROM {table} WHERE id=%s', [sample.pk])
            values = list(cursor.fetchone())
        barrier = Barrier(2)
        with TemporaryDirectory(prefix='four-core-sqlite-') as directory:
            database = Path(directory) / 'controlled.sqlite3'

            def connect() -> sqlite3.Connection:
                database_connection = sqlite3.connect(database, timeout=10)
                database_connection.create_collation('ascii_bin', lambda a, b: (a > b) - (a < b))
                return database_connection

            with closing(connect()) as setup:
                setup.execute(ddl)

            def insert(index: int) -> str:
                row = list(values)
                row[columns.index('public_id')] = str(index).zfill(26)
                with closing(connect()) as writer, writer:
                    barrier.wait(timeout=10)
                    try:
                        writer.execute(
                            f'INSERT INTO {table} ({column_sql}) VALUES '
                            f'({", ".join("?" for _ in columns)})', row,
                        )
                        return 'created'
                    except sqlite3.IntegrityError as error:
                        self.assertIn('pending_task_key', str(error))
                        return 'unique-conflict'

            with ThreadPoolExecutor(max_workers=2) as pool:
                self.assertEqual(sorted(pool.map(insert, [1, 2])), ['created', 'unique-conflict'])
            with closing(connect()) as reader:
                self.assertEqual(reader.execute(
                    f"SELECT count(*) FROM {table} WHERE status='PENDING'",
                ).fetchone()[0], 1)

    def test_0017_duplicate_preflight_stops_without_changing_history(self) -> None:
        # Use a shadow legacy table in the isolated connection, without a generated slot.
        migration = import_module(
            'apps.experiments.migrations.0017_taskextensionrequest_pending_task_key',
        )
        historical = apps.get_model('experiments', 'TaskExtensionRequest')
        from django.db import models

        class LegacyRequest(models.Model):
            task_id = models.BigIntegerField()
            status = models.CharField(max_length=16)

            class Meta:
                app_label = 'experiments'
                db_table = 'four_core_isolated_legacy_extension'
                managed = False

        with connection.cursor() as cursor:
            cursor.execute('CREATE TABLE four_core_isolated_legacy_extension '
                           '(id integer PRIMARY KEY, task_id bigint, status varchar(16))')
            cursor.executemany(
                'INSERT INTO four_core_isolated_legacy_extension VALUES (%s, %s, %s)',
                [(1, 7, 'PENDING'), (2, 7, 'PENDING')],
            )
        before = list(LegacyRequest.objects.values())
        registry = SimpleNamespace(get_model=lambda *args: LegacyRequest)
        with self.assertRaisesRegex(RuntimeError, 'will not modify or delete'):
            migration.reject_existing_duplicates(registry, SimpleNamespace(connection=connection))
        self.assertEqual(before, list(LegacyRequest.objects.values()))
        self.assertIsNotNone(historical._meta.get_field('pending_task_key'))
