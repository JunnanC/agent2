"""Durable workspaces for the assessment runtime queue."""

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from celery import shared_task
from django.db import transaction
from django.db.models import Exists, F, OuterRef, Q
from django.utils import timezone
from docker.errors import APIError

from apps.core.concurrency import compare_and_swap
from apps.experiments.assessment_parts import INACTIVE_TASKS, part_open
from apps.experiments.assessment_workers import _executor
from apps.experiments.models import CodeDraft

from .models import StudentWorkspace
from .runtime import WorkspacePreparationError, WorkspaceRuntime

logger = logging.getLogger(__name__)


def capacity_denial(error: Exception) -> bool:
    cause = error.__cause__ if isinstance(error, WorkspacePreparationError) else error
    # These are policy-adapter denials, not successful Engine admission. Only
    # this explicit typed response is retryable; unknown 403s remain failures.
    return isinstance(cause, APIError) and cause.status_code == 403 and cause.explanation in {
        'p02 runtime container budget exhausted', 'p02 runtime CPU/memory budget exhausted',
        'p02 volume budget exhausted',
    }


def dispatch_workspace_preparation(workspace_id: int, trace_id: str) -> None:
    try:
        sync_student_workspace.delay(workspace_id, trace_id)
    except Exception:
        logger.exception('Student workspace preparation dispatch failed', extra={
            'id': workspace_id, 'trace_id': trace_id, 'stage': 'WORKSPACE_DISPATCH_FAILED',
        })
        with transaction.atomic():
            workspace = StudentWorkspace.objects.select_for_update().filter(pk=workspace_id).first()
            # A delayed callback cannot overwrite a newer retry or completed worker.
            if (workspace and workspace.status == StudentWorkspace.Status.PENDING
                    and workspace.preparation_trace_id == trace_id):
                compare_and_swap(
                    StudentWorkspace, pk=workspace.pk, expected_version=workspace.row_version,
                    changes={'status': StudentWorkspace.Status.FAILED,
                             'preparation_error': 'WORKSPACE_DISPATCH_FAILED'},
                )


@contextmanager
def workspace_runtime(workspace: StudentWorkspace) -> Iterator[WorkspaceRuntime]:
    client, executor = _executor(workspace.task, workspace.container_name)
    try:
        yield WorkspaceRuntime(executor, workspace)
    finally:
        client.close()


def sync_drafts(runtime: WorkspaceRuntime, container: Any, workspace: StudentWorkspace) -> None:
    timestamp = timezone.now()
    drafts = list(CodeDraft.objects.filter(task=workspace.task).select_related("question"))
    runtime.sync(container, drafts)
    compare_and_swap(
        StudentWorkspace,
        pk=workspace.pk,
        expected_version=workspace.row_version,
        changes={"synced_at": timestamp, "status": StudentWorkspace.Status.RUNNING,
                 "preparation_error": ""},
    )


@shared_task(name="apps.workspaces.sync_student_workspace")
def sync_student_workspace(workspace_id: int, trace_id: str = "") -> None:
    with transaction.atomic():
        workspace = StudentWorkspace.objects.select_for_update().filter(pk=workspace_id).first()
        if workspace is None or workspace.preparation_trace_id != trace_id:
            return
        if not part_open(workspace.task, workspace.expires_at):
            if workspace.status != StudentWorkspace.Status.EXPIRED:
                with workspace_runtime(workspace) as runtime:
                    runtime.release_container()
                compare_and_swap(
                    StudentWorkspace,
                    pk=workspace.pk,
                    expected_version=workspace.row_version,
                    changes={"status": StudentWorkspace.Status.EXPIRED},
                )
            return
        # The row lock serializes deliveries; a duplicate queued message must
        # neither retry FAILED nor prepare an already synchronized RUNNING row.
        if workspace.status == StudentWorkspace.Status.FAILED:
            return
        if (workspace.status == StudentWorkspace.Status.RUNNING and workspace.synced_at
                and not CodeDraft.objects.filter(task=workspace.task,
                    updated_at__gt=workspace.synced_at).exists()):
            return
        stage = "WORKSPACE_EXECUTOR_FAILED"
        try:
            with workspace_runtime(workspace) as runtime:
                stage = "WORKSPACE_CONTAINER_PREPARE_FAILED"
                container = runtime.ensure()
                stage = "WORKSPACE_DRAFT_SYNC_FAILED"
                sync_drafts(runtime, container, workspace)
        except Exception as exc:
            if isinstance(exc, WorkspacePreparationError):
                stage = exc.code
            from apps.agents.private_diagnostics import record_private_ai_diagnostic

            cause = exc.__cause__ if isinstance(exc, WorkspacePreparationError) else exc
            record_private_ai_diagnostic('workspace-preparation', {
                'task_id': workspace.task.public_id,
                'preparation_trace_id': workspace.preparation_trace_id,
                'stage': stage, 'adapter_driver': workspace.task.runtime_adapter_driver,
                'cause_type': type(cause).__name__,
                'engine_status': getattr(cause, 'status_code', None),
                'cause': str(cause),
            })
            logger.exception("Student workspace could not be prepared", extra={
                "id": workspace_id, "trace_id": workspace.preparation_trace_id, "stage": stage,
            })
            compare_and_swap(
                StudentWorkspace,
                pk=workspace.pk,
                expected_version=workspace.row_version,
                changes={
                    "status": StudentWorkspace.Status.PENDING if capacity_denial(exc)
                    else StudentWorkspace.Status.FAILED,
                    "preparation_error": 'WORKSPACE_CAPACITY_PENDING' if capacity_denial(exc)
                    else stage,
                },
            )


@shared_task(name="apps.workspaces.dispatch_student_workspaces")
def dispatch_student_workspaces() -> None:
    now = timezone.now()
    dirty = CodeDraft.objects.filter(
        task_id=OuterRef("task_id"),
        updated_at__gt=OuterRef("synced_at"),
    )
    rows = (
        StudentWorkspace.objects.annotate(dirty=Exists(dirty))
        .filter(
            Q(status="PENDING")
            | Q(status="RUNNING", dirty=True)
            | Q(expires_at__lte=now)
            | Q(task__publication__status="WITHDRAWN")
            | Q(
                task__publication__status="CLOSED",
                expires_at__lte=F("task__publication__window_end"),
            )
            | Q(task__status__in=INACTIVE_TASKS)
            | Q(task__publication__template_version__isnull=True,
                task__assessmentsession__submitted_at__isnull=False)
            | ~Q(task__enrollment__status="ACTIVE")
        )
        .exclude(status="EXPIRED")
        .order_by("updated_at")
    )
    for workspace_id, trace_id in rows.values_list("pk", "preparation_trace_id")[:100]:
        sync_student_workspace.delay(workspace_id, trace_id)
