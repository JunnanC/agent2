"""Application gates with explicit runtime/queue doubles; no container was started."""

from contextlib import nullcontext
from unittest.mock import Mock, patch
from uuid import uuid4

from django.test import TestCase

from apps.experiments.assessment_workers import _finish
from apps.experiments.models import AssessmentRun, ProgrammingSubmission
from apps.experiments.workspace_assessment import complete_attempt
from apps.workspaces.models import StudentWorkspace, WorkspaceSnapshot
from apps.workspaces.runtime import WorkspacePreparationError, WorkspaceRuntime
from apps.workspaces.tasks import sync_student_workspace

from . import test_workspace_assessment as fixtures


class R14WorkspaceTests(TestCase):
    setUp = fixtures.WorkspaceAssessmentTests.setUp
    _login = fixtures.WorkspaceAssessmentTests._login
    _program = fixtures.WorkspaceAssessmentTests._program
    _post = fixtures.WorkspaceAssessmentTests._post
    _snapshot = fixtures.WorkspaceAssessmentTests._snapshot

    def test_old_preparation_delivery_cannot_prepare_new_generation(self) -> None:
        self._program(2)
        first = self._post("/workspace", {}, "first")
        workspace = StudentWorkspace.objects.get(task=self.task)
        StudentWorkspace.objects.filter(pk=workspace.pk).update(status="FAILED")
        with (
            patch("apps.workspaces.tasks.sync_student_workspace.delay") as dispatch,
            self.captureOnCommitCallbacks(execute=True),
        ):
            retry = self._post("/workspace", {}, "retry")
            repeated = self._post("/workspace", {}, "repeat")
        assert dispatch.call_count == 1
        assert dispatch.call_args.args == (workspace.pk, retry["preparation_trace_id"])
        assert repeated["preparation_trace_id"] == retry["preparation_trace_id"]
        runtime = Mock()
        with patch("apps.workspaces.tasks.workspace_runtime", return_value=nullcontext(runtime)):
            sync_student_workspace(workspace.pk, first["preparation_trace_id"])
            sync_student_workspace(workspace.pk)  # legacy delayed message without a generation
            runtime.ensure.assert_not_called()
            sync_student_workspace(workspace.pk, retry["preparation_trace_id"])
        workspace.refresh_from_db()
        assert workspace.status == "RUNNING"
        assert runtime.ensure.call_count == 1
        before = workspace.row_version
        self._post("/workspace", {}, "running-reopen")
        workspace.refresh_from_db()
        assert workspace.status == "RUNNING" and workspace.row_version == before

    def test_pending_and_failed_api_rejection_has_zero_run_snapshot_dispatch_effects(self) -> None:
        question = self._program(2)
        self._post("/workspace", {}, "enter")
        url = f"{self.path}/questions/{question.public_id}"
        draft = self.student_client.get(url + "/code/python", **self.student_headers).json()["data"]
        snapshots = WorkspaceSnapshot.objects.count()
        for state in ["FAILED", "PENDING"]:
            StudentWorkspace.objects.filter(task=self.task).update(status=state)
            for mode in ["self-test", "final-run"]:
                with (
                    patch("apps.experiments.workspace_assessment.create_code_snapshot") as snapshot,
                    patch("apps.experiments.assessment_workers.run_assessment_job.delay") as queue,
                ):
                    response = self.student_client.post(
                        url + "/" + mode,
                        {
                            "language": "python",
                            "row_version": draft["row_version"],
                            "stdin": "",
                        },
                        content_type="application/json",
                        HTTP_IDEMPOTENCY_KEY=state + mode,
                        **self.student_headers,
                    )
                assert response.status_code == 409
                snapshot.assert_not_called()
                queue.assert_not_called()
        assert AssessmentRun.objects.count() == 0
        assert WorkspaceSnapshot.objects.count() == snapshots

    def test_old_attempt_callbacks_are_fenced_before_new_preparation(self) -> None:
        question = self._program(2)
        self._post("/workspace", {}, "enter")
        workspace = StudentWorkspace.objects.get(task=self.task)
        StudentWorkspace.objects.filter(pk=workspace.pk).update(status="RUNNING")
        url = f"{self.path}/questions/{question.public_id}"
        draft = self.student_client.get(url + "/code/python", **self.student_headers).json()["data"]
        with patch(
            "apps.experiments.workspace_assessment.create_code_snapshot", side_effect=self._snapshot
        ):
            result = self._post(
                f"/questions/{question.public_id}/final-run",
                {
                    "language": "python",
                    "row_version": draft["row_version"],
                    "stdin": "",
                },
                "attempt",
                code=201,
            )
        run = AssessmentRun.objects.get(pk=result["id"])
        run.status, run.lease_token = "RUNNING", uuid4()
        AssessmentRun.objects.filter(pk=run.pk).update(
            status=run.status,
            lease_token=run.lease_token,
        )
        StudentWorkspace.objects.filter(pk=workspace.pk).update(status="FAILED")
        retry = self._post("/workspace", {}, "retry")
        complete_attempt(
            run, all_passed=True, result={"case_results": [], "result_status": "PASSED"}
        )
        _finish(run, status="COMPLETED", result_status="PASSED", stdout="stale")
        run.refresh_from_db()
        workspace.refresh_from_db()
        assert run.status == "COMPLETED" and run.result_status == "WORKSPACE_GENERATION_CHANGED"
        assert run.stdout != "stale"
        assert not ProgrammingSubmission.objects.exists()
        assert workspace.status == "PENDING"
        assert workspace.preparation_trace_id == retry["preparation_trace_id"]

    def test_executor_and_container_failures_remain_failed_and_observable(self) -> None:
        self._program(2)
        self._post("/workspace", {}, "enter")
        workspace = StudentWorkspace.objects.get(task=self.task)
        with patch("apps.workspaces.tasks.workspace_runtime", side_effect=RuntimeError("executor")):
            sync_student_workspace(workspace.pk, workspace.preparation_trace_id)
        workspace.refresh_from_db()
        assert workspace.status == "FAILED"
        assert workspace.preparation_error == "WORKSPACE_EXECUTOR_FAILED"

    def test_container_failure_stage_is_safe_and_preserves_the_original_exception(self) -> None:
        from docker.errors import NotFound

        self._program(2)
        self._post("/workspace", {}, "enter")
        workspace = StudentWorkspace.objects.get(task=self.task)
        executor = Mock()
        executor.client.containers.get.side_effect = NotFound("absent")
        failure = RuntimeError("controlled volume error")
        executor.client.volumes.get.side_effect = NotFound("absent")
        executor.client.volumes.create.side_effect = failure
        runtime = WorkspaceRuntime(executor, workspace)
        with self.assertRaises(WorkspacePreparationError) as error:
            runtime.ensure()
        assert error.exception.code == "WORKSPACE_VOLUME_CREATE_FAILED"
        assert error.exception.__cause__ is failure
        executor.client.containers.create.assert_not_called()
