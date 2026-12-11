"""Typed worker-cause evidence with a controlled failing adapter, never real Engine success."""

import json
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from django.test import TestCase, override_settings
from docker.errors import APIError

from apps.experiments.tests import test_workspace_assessment as fixtures
from apps.workspaces.models import StudentWorkspace
from apps.workspaces.runtime import WorkspacePreparationError
from apps.workspaces.tasks import (
    capacity_denial,
    dispatch_student_workspaces,
    sync_student_workspace,
)


class R16PreparationDiagnostics(TestCase):
    setUp = fixtures.WorkspaceAssessmentTests.setUp
    _login = fixtures.WorkspaceAssessmentTests._login
    _program = fixtures.WorkspaceAssessmentTests._program
    _post = fixtures.WorkspaceAssessmentTests._post

    def test_stage_and_cause_are_distinct_private_evidence(self) -> None:
        self._program(2)
        self._post('/workspace', {}, 'r16-enter')
        workspace = StudentWorkspace.objects.get(task=self.task)
        cause = RuntimeError('controlled-cause-not-a-real-engine-failure')
        failure = WorkspacePreparationError('WORKSPACE_CONTAINER_CREATE_FAILED')
        failure.__cause__ = cause
        runtime = Mock()
        runtime.ensure.side_effect = failure
        with TemporaryDirectory() as directory:
            with (
                override_settings(PRIVATE_AI_DIAGNOSTICS_DIR=directory),
                patch('apps.workspaces.tasks.workspace_runtime', return_value=nullcontext(runtime)),
            ):
                sync_student_workspace(workspace.pk, workspace.preparation_trace_id)
            records = [json.loads(p.read_text('utf-8')) for p in Path(directory).glob('*.json')]
        assert len(records) == 1
        assert records[0]['stage'] == 'WORKSPACE_CONTAINER_CREATE_FAILED'
        assert records[0]['cause_type'] == 'RuntimeError'
        assert records[0]['engine_status'] is None
        assert records[0]['cause'] == str(cause)
        workspace.refresh_from_db()
        assert workspace.status == 'FAILED'
        runtime.sync.assert_not_called()

    def test_policy_capacity_denial_waits_without_admitting_runs(self) -> None:
        self._program(2)
        self._post('/workspace', {}, 'r16-capacity')
        workspace = StudentWorkspace.objects.get(task=self.task)
        cause = APIError('capacity', response=Mock(status_code=403),
                         explanation='p02 runtime container budget exhausted')
        failure = WorkspacePreparationError('WORKSPACE_CONTAINER_CREATE_FAILED')
        failure.__cause__ = cause
        runtime = Mock()
        runtime.ensure.side_effect = failure
        with patch('apps.workspaces.tasks.workspace_runtime', return_value=nullcontext(runtime)):
            sync_student_workspace(workspace.pk, workspace.preparation_trace_id)
        workspace.refresh_from_db()
        assert workspace.status == 'PENDING'
        assert workspace.preparation_error == 'WORKSPACE_CAPACITY_PENDING'
        runtime.sync.assert_not_called()
        assert not capacity_denial(APIError('denied', response=Mock(status_code=403),
                                            explanation='different policy failure'))

    def test_overall_hand_in_dispatches_cleanup_before_future_deadline(self) -> None:
        from django.utils import timezone

        from apps.experiments.models import AssessmentSession, CodeDraft

        self._program(2)
        self._post('/workspace', {}, 'r16-finish')
        type(self.task.publication).objects.filter(pk=self.task.publication_id).update(
            template_version=None,
        )
        workspace = StudentWorkspace.objects.get(task=self.task)
        StudentWorkspace.objects.filter(pk=workspace.pk).update(
            status='RUNNING', synced_at=timezone.now(),
        )
        AssessmentSession.objects.filter(task=self.task).update(submitted_at=timezone.now())
        before = CodeDraft.objects.filter(task=self.task).count()
        with patch('apps.workspaces.tasks.sync_student_workspace.delay') as dispatch:
            dispatch_student_workspaces()
        dispatch.assert_called_once_with(workspace.pk, workspace.preparation_trace_id)
        runtime = Mock()
        with patch('apps.workspaces.tasks.workspace_runtime', return_value=nullcontext(runtime)):
            sync_student_workspace(workspace.pk, workspace.preparation_trace_id)
        workspace.refresh_from_db()
        assert workspace.status == 'EXPIRED'
        runtime.release_container.assert_called_once()
        runtime.remove.assert_not_called()
        assert CodeDraft.objects.filter(task=self.task).count() == before
