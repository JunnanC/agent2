"""Freeze the three independently saved parts in one explicit student hand-in."""

from typing import Any

from django.db import transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.core.audit import append_audit
from apps.core.concurrency import compare_and_swap
from apps.core.errors import RowVersionConflict, StateConflict
from apps.labtemplates.questions import CHOICE_TYPES
from apps.reports.models import ReportSubmission

from .assessment import _draft, _task, submit_choices
from .assessment_parts import questions_for, require_part_open
from .models import AssessmentRun, AssessmentSection, AssessmentSession, ExperimentTask


@transaction.atomic
def submit_overall(
    *,
    actor: User,
    task_id: str,
    choices: dict[str, int],
    programs: dict[str, dict[str, Any]],
    report_version: int | None,
    confirm_incomplete: bool,
    trace_id: str,
) -> dict[str, Any]:
    task = _task(actor, task_id, write=True, part="OVERALL")
    session = AssessmentSession.objects.select_for_update().filter(task=task).first()
    if not task.publication.direct_assessment or session is None:
        raise StateConflict(detail={"assessment": "workspace_required"})
    if session.submitted_at:
        raise StateConflict(detail={"assessment": "already_submitted"})
    questions = list(questions_for(task))
    choice_questions = [q for q in questions if q.task_type in CHOICE_TYPES]
    code_questions = [q for q in questions if q.task_type == "PROGRAMMING"]
    if set(choices) != {q.public_id for q in choice_questions} or set(programs) != {
        q.public_id for q in code_questions
    }:
        raise StateConflict(detail={"versions": "complete_question_set_required"})
    for part in {"CHOICE" if q.task_type in CHOICE_TYPES else "PROGRAMMING" for q in questions}:
        require_part_open(task, part)
    if task.publication.report_required:
        require_part_open(task, "REPORT")
    if AssessmentRun.objects.filter(task=task, status__in=["PENDING", "RUNNING", "RETRY"]).exists():
        raise StateConflict(detail={"assessment": "wait_for_running_attempts"})
    missing = []
    for index, question in enumerate(choice_questions, 1):
        draft = _draft(task, question)
        if draft.row_version != choices[question.public_id]:
            raise RowVersionConflict()
        if not draft.selected_option_ids:
            missing.append(f"选择题第 {index} 题未作答")
    sources = []
    passed = set(task.programmingsubmission_set.values_list("question_id", flat=True))
    for index, question in enumerate(code_questions, 1):
        value = programs[question.public_id]
        draft = _draft(task, question, value["language"])
        if draft.row_version != value["row_version"]:
            raise RowVersionConflict()
        if question.pk not in passed:
            missing.append(f"编程题第 {index} 题尚未通过最终运行")
            sources.append({
                "question_id": question.public_id,
                "language": draft.language,
                "files": draft.files,
                "run_id": AssessmentRun.objects.filter(
                    task=task, question=question, mode="FINAL", status="COMPLETED",
                    draft_version=draft.row_version, snapshot__language=draft.language,
                ).order_by("-created_at", "-pk").values_list("pk", flat=True).first(),
            })
    report = ReportSubmission.objects.filter(task=task).first()
    if (report.row_version if report else None) != report_version:
        raise RowVersionConflict(detail={"report": "changed"})
    if task.publication.report_required and not report:
        missing.append("实验报告尚未上传")
    if missing and not confirm_incomplete:
        raise StateConflict(detail={"incomplete": missing})
    choice_section = AssessmentSection.objects.filter(task=task, kind="CHOICE").first()
    if choice_questions and (not choice_section or choice_section.status != "SUBMITTED"):
        submit_choices(actor=actor, task_id=task_id, versions=choices, trace_id=trace_id)
    now = timezone.now()
    compare_and_swap(
        AssessmentSession,
        pk=session.pk,
        expected_version=session.row_version,
        changes={
            "submitted_at": now,
            "submission_snapshot": {
                "sources": sources,
                "missing": missing,
                "report_version": report_version,
            },
        },
    )
    task.refresh_from_db()
    compare_and_swap(
        ExperimentTask,
        pk=task.pk,
        expected_version=task.row_version,
        changes={
            "status": "COMPLETED",
            "submitted_at": now,
            "completed_at": now,
            "started_at": task.started_at or now,
            "progress": 100,
        },
    )
    append_audit(
        actor_ref=actor.public_id,
        actor_portal="USER",
        actor_context={},
        action="assessment.overall.submit",
        target_type="experiment_task",
        target_ref=task.public_id,
        course_ref=task.course.public_id,
        after={"missing": missing},
        trace_id=trace_id,
        result="SUCCEEDED",
    )
    return {"submitted_at": now, "missing": missing}
