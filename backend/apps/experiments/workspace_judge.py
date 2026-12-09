"""Workers compare expected output outside the student container."""

import logging
from typing import Any

from django.db import transaction

from apps.provisioning.assessment_judge import ordered_cases
from apps.provisioning.stdio import StdioResult, stdio_outputs_match
from apps.workspaces.models import StudentWorkspace
from apps.workspaces.tasks import sync_drafts, workspace_runtime

from .assessment_workers import _finish, _read_source
from .models import AssessmentRun, ProgrammingSubmission
from .workspace_assessment import attempt_deadline, complete_attempt

logger = logging.getLogger(__name__)


def _cases(run: AssessmentRun) -> list[dict[str, str]]:
    if run.task.template_version_id is None:
        return run.question.question_spec["samples"] + run.question.marking_spec["hidden_cases"]
    return ordered_cases(run.question, run.task.template_version.public_id)


def case_results(
    cases: list[dict[str, str]],
    results: list[StdioResult],
    *,
    visible_count: int,
) -> list[dict[str, Any]]:
    rows = []
    for index, case in enumerate(cases):
        result = results[index] if index < len(results) else StdioResult("NOT_RUN")
        passed = result.status == "PASSED" and stdio_outputs_match(result.stdout, case["output"])
        row: dict[str, Any] = {"number": index + 1, "passed": passed}
        if index < visible_count:
            row.update(
                input=case["input"],
                expected_output=case["output"],
                actual_output=result.stdout,
                stderr=result.stderr,
                status=result.status,
            )
        rows.append(row)
    return rows


def execute_workspace_attempt(run: AssessmentRun) -> None:
    try:
        final = run.mode == AssessmentRun.Mode.FINAL
        cases = _cases(run) if final else []
        inputs = [case["input"] for case in cases] if final else [run.stdin]
        with transaction.atomic():
            workspace = StudentWorkspace.objects.select_for_update().get(task_id=run.task_id)
            deadline = attempt_deadline(run, workspace.task)
            if deadline is None:
                _finish(run, status="COMPLETED", result_status="WINDOW_CLOSED")
                return
            if workspace.status != StudentWorkspace.Status.RUNNING:
                _finish(run, status="COMPLETED", result_status="WORKSPACE_NOT_READY")
                return
            # Read the snapshot only after the locked state gate. A failed or
            # pending workspace must not touch object storage or start runtime
            # work, even for an attempt admitted before the state changed.
            files = _read_source(run.snapshot)
            if ProgrammingSubmission.objects.filter(
                task_id=run.task_id,
                question_id=run.question_id,
            ).exists():
                _finish(run, status="COMPLETED", result_status="ALREADY_SUBMITTED")
                return
            with workspace_runtime(workspace) as runtime:
                container = runtime.ensure()
                sync_drafts(runtime, container, workspace)
                compilation, results = runtime.execute(
                    container=container,
                    language=run.snapshot.language,
                    files=files,
                    inputs=inputs,
                    timeout_seconds=run.question.question_spec["limits"][run.snapshot.language][
                        "timeout_seconds"
                    ],
                    expires_at=deadline,
                )
        if final:
            rows = case_results(
                cases, results, visible_count=len(cases)
                if run.task.template_version_id is None
                else min(2, len(run.question.question_spec["samples"])),
            )
            passed = bool(rows) and all(case["passed"] for case in rows)
            status = "PASSED" if passed else "COMPILE_ERROR" if compilation else "FAILED"
            complete_attempt(
                run,
                all_passed=passed,
                result={
                    "case_results": rows,
                    "result_status": status,
                    "stderr": compilation.stderr if compilation else "",
                },
            )
        else:
            result = compilation or results[0]
            _finish(
                run,
                status="COMPLETED",
                stdout=result.stdout,
                stderr=result.stderr,
                result_status="COMPILE_ERROR" if compilation else result.status,
            )
    except Exception:
        logger.exception("Workspace attempt failed", extra={"run_id": run.pk})
        if run.attempt_count >= 5:
            _finish(run, status="COMPLETED", result_status="PLATFORM_ERROR")
        else:
            _finish(run, status="RETRY")
