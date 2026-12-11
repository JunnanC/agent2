"""These tests only count as concurrency evidence when run on actual MySQL."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from typing import Any
from unittest import skipUnless
from unittest.mock import patch

from django.db import IntegrityError, close_old_connections, connection, transaction
from django.test import TransactionTestCase, override_settings

from apps.experiments.errors import TaskExtensionConflict
from apps.experiments.models import TaskExtensionRequest
from apps.experiments.services import request_extension

from . import test_direct_experiment as fixtures


@skipUnless(connection.vendor == 'mysql',
            'requires real MySQL generated unique index and row locks')
@override_settings(AUTO_PROVISION_ON_ASSIGNMENT=False)
class R17ExtensionMySQLTests(TransactionTestCase):
    _login = fixtures.TestDirectExperiment._login
    make_publication = fixtures.TestDirectExperiment.make_publication

    def setUp(self) -> None:
        relay = patch('apps.core.tasks.relay_outbox.apply_async')
        relay.start()
        self.addCleanup(relay.stop)
        fixtures.TestDirectExperiment.setUp(self)
        self.task = self.make_publication(report_max='0').tasks.get()

    def test_distinct_requests_serialize_to_one_pending_record(self) -> None:
        gate = Barrier(4)
        original = self.task.effective_deadline

        def send(index: Any) -> Any:
            close_old_connections()
            try:
                gate.wait(timeout=10)
                request_extension(task_id=self.task.public_id, actor=self.student,
                    data={'requested_deadline': original + timedelta(days=1),
                          'reason': f'new-key-and-reason-{index}'}, context=self.context)
                return 'created'
            except TaskExtensionConflict:
                return 'conflict'
            finally:
                close_old_connections()

        from apps.courses.services import ActorContext

        self.context = ActorContext(actor_ref=self.student.public_id, portal='USER',
                                    trace_id='mysql-extension')
        with ThreadPoolExecutor(max_workers=4) as pool:
            assert sorted(pool.map(send, range(4))) == ['conflict'] * 3 + ['created']
        assert TaskExtensionRequest.objects.filter(task=self.task, status='PENDING').count() == 1
        self.task.refresh_from_db()
        assert self.task.effective_deadline == original

    def test_generated_unique_index_also_rejects_concurrent_service_bypass(self) -> None:
        gate = Barrier(2)
        original = self.task.effective_deadline

        def insert(_index: Any) -> Any:
            close_old_connections()
            try:
                gate.wait(timeout=10)
                with transaction.atomic():
                    TaskExtensionRequest.objects.create(task=self.task, requested_by=self.student,
                        original_deadline=original, requested_deadline=original + timedelta(days=1),
                        reason='raw-writer')
                return 'created'
            except IntegrityError:
                return 'conflict'
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            assert sorted(pool.map(insert, range(2))) == ['conflict', 'created']
        assert TaskExtensionRequest.objects.filter(task=self.task, status='PENDING').count() == 1
