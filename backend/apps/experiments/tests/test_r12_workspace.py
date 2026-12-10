"""Application-only workspace probes. No real runtime, container or execution."""

from contextlib import nullcontext
from unittest.mock import Mock, patch

from django.test import TestCase

from apps.agents.tests.test_r12_research import record
from apps.experiments.models import AssessmentRun
from apps.experiments.tests import test_workspace_assessment as workspace_fixtures
from apps.workspaces.models import StudentWorkspace
from apps.workspaces.tasks import sync_student_workspace


class R12WorkspaceTests(TestCase):
    setUp = workspace_fixtures.WorkspaceAssessmentTests.setUp
    _login = workspace_fixtures.WorkspaceAssessmentTests._login
    _program = workspace_fixtures.WorkspaceAssessmentTests._program
    _post = workspace_fixtures.WorkspaceAssessmentTests._post
    _snapshot = workspace_fixtures.WorkspaceAssessmentTests._snapshot

    def test_repeated_entry_does_not_redispatch_or_replace_attempt_trace(self):
        self._program(2)
        with (patch('apps.workspaces.tasks.sync_student_workspace.delay') as dispatch,
              self.captureOnCommitCallbacks(execute=True)):
            first = self._post('/workspace', {}, 'first-entry')
            second = self._post('/workspace', {}, 'second-entry')
        record('workspace-entry-dedup', {'first': first, 'second': second,
            'dispatches': dispatch.call_count, 'rows': StudentWorkspace.objects.count()})
        assert dispatch.call_count == 1
        assert first['preparation_trace_id'] == second['preparation_trace_id']
        assert StudentWorkspace.objects.count() == 1

    def test_clean_running_worker_delivery_is_idempotent(self):
        self._program(2)
        self._post('/workspace', {}, 'first-entry')
        workspace = StudentWorkspace.objects.get(task=self.task)
        runtime = Mock()
        with patch('apps.workspaces.tasks.workspace_runtime', return_value=nullcontext(runtime)):
            sync_student_workspace(
                workspace.pk, StudentWorkspace.objects.get(pk=workspace.pk).preparation_trace_id,
            )
            sync_student_workspace(
                workspace.pk, StudentWorkspace.objects.get(pk=workspace.pk).preparation_trace_id,
            )
        record('workspace-worker-dedup', {'ensure_calls': runtime.ensure.call_count,
            'sync_calls': runtime.sync.call_count})
        assert runtime.ensure.call_count == runtime.sync.call_count == 1

    def test_failed_retry_trace_and_stage_diagnostics(self):
        self._program(2)
        initial = self._post('/workspace', {}, 'first-entry')
        workspace = StudentWorkspace.objects.get(task=self.task)
        runtime = Mock()
        runtime.ensure.side_effect = RuntimeError('controlled prepare failure')
        with patch('apps.workspaces.tasks.workspace_runtime', return_value=nullcontext(runtime)):
            sync_student_workspace(
                workspace.pk, StudentWorkspace.objects.get(pk=workspace.pk).preparation_trace_id,
            )
        failed = self.student_client.get(self.path + '/workspace', **self.student_headers).json()
        with (patch('apps.workspaces.tasks.sync_student_workspace.delay') as dispatch,
              self.captureOnCommitCallbacks(execute=True)):
            retry = self._post('/workspace', {}, 'retry-entry')
            repeated = self._post('/workspace', {}, 'retry-entry-duplicate-click')
        runtime.ensure.side_effect = None
        runtime.sync.side_effect = RuntimeError('controlled sync failure')
        with patch('apps.workspaces.tasks.workspace_runtime', return_value=nullcontext(runtime)):
            sync_student_workspace(
                workspace.pk, StudentWorkspace.objects.get(pk=workspace.pk).preparation_trace_id,
            )
        settled = self.student_client.get(self.path + '/workspace', **self.student_headers).json()
        record('workspace-retry-stages', {'initial': initial, 'failed': failed, 'retry': retry,
            'repeated': repeated, 'settled': settled, 'dispatches': dispatch.call_count,
            'real_runtime': False})
        assert failed['data']['status'] == 'FAILED'
        assert failed['data']['error_code'] == 'WORKSPACE_CONTAINER_PREPARE_FAILED'
        assert retry['status'] == repeated['status'] == 'PENDING'
        assert retry['preparation_trace_id'] != initial['preparation_trace_id']
        assert retry['preparation_trace_id'] == repeated['preparation_trace_id']
        assert dispatch.call_count == 1
        assert settled['data']['error_code'] == 'WORKSPACE_DRAFT_SYNC_FAILED'

    def test_attempt_api_rejects_failed_and_pending_workspace(self):
        question = self._program(2)
        self._post('/workspace', {}, 'first-entry')
        url = f'{self.path}/questions/{question.public_id}'
        draft = self.student_client.get(url + '/code/python', **self.student_headers).json()['data']
        results = []
        for mode, status in [('self-test', 'FAILED'), ('final-run', 'PENDING')]:
            StudentWorkspace.objects.filter(task=self.task).update(status=status)
            with patch('apps.experiments.workspace_assessment.create_code_snapshot',
                       side_effect=self._snapshot) as snapshot:
                response = self.student_client.post(url + '/' + mode, {
                    'language': 'python', 'row_version': draft['row_version'], 'stdin': '',
                }, content_type='application/json', HTTP_IDEMPOTENCY_KEY='gate-' + mode,
                    **self.student_headers)
            results.append({'mode': mode, 'status': status, 'http': response.status_code,
                            'response': response.json(), 'snapshot_calls': snapshot.call_count})
        record('workspace-api-gate', {'results': results, 'real_runtime': False})
        assert all(r['http'] == 409 and r['snapshot_calls'] == 0 for r in results)
        assert AssessmentRun.objects.count() == 0

    def test_worker_rechecks_workspace_before_execution_and_does_not_run_not_ready_attempt(self):
        question = self._program(2)
        self._post('/workspace', {}, 'worker-gate-entry')
        workspace = StudentWorkspace.objects.get(task=self.task)
        StudentWorkspace.objects.filter(pk=workspace.pk).update(
            status=StudentWorkspace.Status.FAILED,
        )
        draft = self.student_client.get(
            f'{self.path}/questions/{question.public_id}/code/python',
            **self.student_headers,
        ).json()['data']
        with patch(
            'apps.experiments.workspace_assessment.create_code_snapshot',
            side_effect=self._snapshot,
        ):
            response = self.student_client.post(
                f'{self.path}/questions/{question.public_id}/self-test',
                {'language': 'python', 'row_version': draft['row_version'], 'stdin': ''},
                content_type='application/json', HTTP_IDEMPOTENCY_KEY='worker-gate',
                **self.student_headers,
            )
        assert response.status_code == 409
        assert not AssessmentRun.objects.exists()

    def test_existing_attempt_worker_gate_finishes_without_runtime_when_workspace_fails(self):
        from datetime import timedelta
        from uuid import uuid4

        from django.utils import timezone

        from apps.experiments.workspace_judge import execute_workspace_attempt

        question = self._program(2)
        self._post('/workspace', {}, 'worker-existing-entry')
        workspace = StudentWorkspace.objects.get(task=self.task)
        StudentWorkspace.objects.filter(pk=workspace.pk).update(
            status=StudentWorkspace.Status.RUNNING,
        )
        draft = self.student_client.get(
            f'{self.path}/questions/{question.public_id}/code/python',
            **self.student_headers,
        ).json()['data']
        with patch(
            'apps.experiments.workspace_assessment.create_code_snapshot',
            side_effect=self._snapshot,
        ):
            response = self.student_client.post(
                f'{self.path}/questions/{question.public_id}/self-test',
                {'language': 'python', 'row_version': draft['row_version'], 'stdin': ''},
                content_type='application/json', HTTP_IDEMPOTENCY_KEY='worker-existing',
                **self.student_headers,
            )
        assert response.status_code == 201
        run = AssessmentRun.objects.get(pk=response.json()['data']['id'])
        lease = uuid4()
        AssessmentRun.objects.filter(pk=run.pk).update(
            status='RUNNING', lease_token=lease,
            lease_until=timezone.now() + timedelta(minutes=5),
        )
        run.refresh_from_db()
        StudentWorkspace.objects.filter(pk=workspace.pk).update(
            status=StudentWorkspace.Status.FAILED,
        )
        with (
            patch('apps.experiments.workspace_judge._read_source') as read_source,
            patch('apps.experiments.workspace_judge.workspace_runtime') as runtime,
        ):
            execute_workspace_attempt(run)
        run.refresh_from_db()
        assert run.status == 'COMPLETED'
        assert run.result_status == 'WORKSPACE_NOT_READY'
        read_source.assert_not_called()
        runtime.assert_not_called()

    def test_dispatch_failure_is_visible_and_old_callback_cannot_fail_new_attempt(self):
        from apps.workspaces.tasks import dispatch_workspace_preparation

        self._program(2)
        with (patch('apps.workspaces.tasks.sync_student_workspace.delay',
                    side_effect=RuntimeError('controlled queue unavailable')),
              self.captureOnCommitCallbacks(execute=True)):
            first = self._post('/workspace', {}, 'dispatch-fail')
        workspace = StudentWorkspace.objects.get(task=self.task)
        assert workspace.status == 'FAILED'
        assert workspace.preparation_error == 'WORKSPACE_DISPATCH_FAILED'
        with (patch('apps.workspaces.tasks.sync_student_workspace.delay') as dispatch,
              self.captureOnCommitCallbacks(execute=True)):
            retry = self._post('/workspace', {}, 'dispatch-retry')
        assert dispatch.call_count == 1
        with patch('apps.workspaces.tasks.sync_student_workspace.delay',
                   side_effect=RuntimeError('old callback failure')):
            dispatch_workspace_preparation(workspace.pk, first['preparation_trace_id'])
        workspace.refresh_from_db()
        assert workspace.status == 'PENDING'
        assert workspace.preparation_trace_id == retry['preparation_trace_id']
        record('workspace-dispatch-failure', {'first': first, 'retry': retry,
            'old_callback_preserved_new_attempt': True, 'real_queue': False})
