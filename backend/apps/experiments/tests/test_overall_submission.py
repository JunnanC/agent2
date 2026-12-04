from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone

from apps.experiments.grade_release import _snapshot
from apps.experiments.models import AssessmentSession, CodeDraft, TaskPublication
from apps.reports.models import ReportSubmission

from . import test_direct_experiment as direct_fixture
from .test_direct_experiment import word_file


class TestOverallSubmission(TestCase):
    setUp = direct_fixture.TestDirectExperiment.setUp
    _login = direct_fixture.TestDirectExperiment._login
    make_publication = direct_fixture.TestDirectExperiment.make_publication

    def prepare(self, *, program=False):
        publication = self.make_publication(program=program)
        task = publication.tasks.get()
        question = publication.chapter_snapshots.get().task_snapshots.get()
        self.path = f"/api/v2/tasks/{task.public_id}"
        self.teaching = self.course_url + f"/tasks/{task.public_id}"
        assert self.post("/workspace", {}, "enter").status_code == 200
        return publication, task, question

    def post(self, suffix, body, key):
        return self.student_client.post(
            self.path + suffix,
            body,
            content_type="application/json",
            HTTP_IDEMPOTENCY_KEY=key,
            **self.student_headers,
        )

    def test_incomplete_requires_confirmation_and_locks_every_part_after_hand_in(self):
        publication, task, question = self.prepare()
        path = f"/questions/{question.public_id}/draft"
        draft = self.student_client.get(self.path + path, **self.student_headers).json()["data"]
        body = {
            "choices": {question.public_id: draft["row_version"]},
            "programs": {},
            "report_version": None,
            "confirm_incomplete": False,
        }
        denied = self.post("/assessment/submit", body, "missing")
        assert denied.status_code == 409, denied.content
        assert len(denied.json()["error"]["detail"]["incomplete"]) == 2
        assert not AssessmentSession.objects.get(task=task).submitted_at
        assert (
            self.teacher.get(self.teaching + "/assessment", **self.teacher_headers).status_code
            == 404
        )
        assert (
            self.teacher.get(
                self.teaching + "/assessment/parts", **self.teacher_headers
            ).status_code
            == 404
        )
        assert (
            self.teacher.get(
                self.course_url + "/assessment-reviews",
                **self.teacher_headers,
            ).json()["data"]["rows"]
            == []
        )
        body["confirm_incomplete"] = True
        for _ in range(2):
            receipt = self.post("/assessment/submit", body, "confirmed")
            assert receipt.status_code == 200, receipt.content
        assert self.post("/assessment/submit", body, "again").status_code == 409
        assert AssessmentSession.objects.get(task=task).submitted_at
        assert (
            self.teacher.get(self.teaching + "/assessment", **self.teacher_headers).status_code
            == 200
        )
        data = self.student_client.get(self.path + "/assessment", **self.student_headers).json()[
            "data"
        ]
        assert data["submitted_at"] and data["all_submitted"]
        assert not any(part["editable"] for part in data["parts"])
        edit = self.student_client.put(
            self.path + path,
            {"selected_option_ids": ["a"]},
            content_type="application/json",
            HTTP_IF_MATCH=f'"{draft["row_version"]}"',
            **self.student_headers,
        )
        assert edit.status_code == 409, edit.content
        task.refresh_from_db()
        assert task.status == "COMPLETED"

    def test_report_is_private_until_overall_submission_including_file_grants(self):
        _, task, question = self.prepare()
        store = Mock()
        store.put_stream.return_value = SimpleNamespace(version_id="v1")
        with (
            patch("apps.reports.assessment_reports.object_storage", return_value=store),
            patch("apps.reports.assessment_reports.ClamAVScanner") as scanner,
        ):
            scanner.return_value.scan.return_value.clean = True
            uploaded = self.student_client.post(
                self.path + "/report",
                {"file": SimpleUploadedFile("report.docx", word_file())},
                HTTP_IDEMPOTENCY_KEY="upload",
                **self.student_headers,
            )
        assert uploaded.status_code == 200, uploaded.content
        report = ReportSubmission.objects.get(task=task)
        assert (
            self.teacher.get(self.teaching + "/report", **self.teacher_headers).status_code == 404
        )
        grant_path = f"/api/v2/files/{report.asset.public_id}/download-grants"
        grant = self.teacher.post(
            grant_path, HTTP_IDEMPOTENCY_KEY="private-file", **self.teacher_headers
        )
        assert grant.status_code == 404, grant.content
        assert (
            self.teacher.get(
                self.course_url + "/experiment-reports",
                **self.teacher_headers,
            ).json()["data"]["rows"]
            == []
        )
        choice = self.student_client.get(
            self.path + f"/questions/{question.public_id}/draft",
            **self.student_headers,
        ).json()["data"]
        body = {
            "choices": {question.public_id: choice["row_version"]},
            "programs": {},
            "report_version": report.row_version + 1,
            "confirm_incomplete": True,
        }
        assert self.post("/assessment/submit", body, "stale-report").status_code == 412
        assert not task.assessmentsession.submitted_at
        body["report_version"] = report.row_version
        assert self.post("/assessment/submit", body, "whole-report").status_code == 200
        assert (
            self.teacher.get(self.teaching + "/report", **self.teacher_headers).status_code == 200
        )

    def test_unpassed_code_is_frozen_and_visible_only_after_confirmation(self):
        _, task, question = self.prepare(program=True)
        draft = self.student_client.get(
            self.path + f"/questions/{question.public_id}/code/python",
            **self.student_headers,
        ).json()["data"]
        body = {
            "choices": {},
            "programs": {
                question.public_id: {"language": "python", "row_version": draft["row_version"]}
            },
            "report_version": None,
            "confirm_incomplete": True,
        }
        assert self.post("/assessment/submit", body, "unfinished-program").status_code == 200
        result = self.teacher.get(self.teaching + "/assessment", **self.teacher_headers)
        assert result.status_code == 200, result.content
        data = result.json()["data"]
        assert data["sources"][0]["files"] == draft["files"]
        assert data["sections"][0]["questions"][0]["passed"] is False
        assert CodeDraft.objects.get(task=task).files == draft["files"]

    def test_published_hidden_cases_are_teacher_only(self):
        publication, _, _ = self.prepare(program=True)
        url = self.course_url + f"/experiment-designs/{publication.public_id}"
        response = self.teacher.get(url, **self.teacher_headers)
        assert response.status_code == 200 and b"private fixture" in response.content
        assert self.student_client.get(url, **self.student_headers).status_code == 403
        response = self.student_client.get(self.path + "/assessment", **self.student_headers)
        assert b"private fixture" not in response.content

    def test_approved_extension_reopens_all_parts_and_delays_grade_release(self):
        publication, task, _ = self.prepare()
        ended = timezone.now() - timedelta(minutes=1)
        future = timezone.now() + timedelta(days=1)
        TaskPublication.objects.filter(pk=publication.pk).update(window_end=ended, status="CLOSED")
        type(task).objects.filter(pk=task.pk).update(effective_deadline=future)
        data = self.student_client.get(self.path + "/assessment", **self.student_headers).json()[
            "data"
        ]
        assert not data["review_only"]
        assert all(part["editable"] for part in data["parts"])
        assert all(
            timezone.datetime.fromisoformat(part["deadline"]) == future for part in data["parts"]
        )
        result = self.teacher.post(
            self.course_url + f"/experiments/{publication.public_id}/grade-release",
            HTTP_IDEMPOTENCY_KEY="still-open",
            **self.teacher_headers,
        )
        assert result.status_code == 409

    def test_unsubmitted_saved_work_is_not_counted_in_published_grade(self):
        _, task, question = self.prepare()
        from apps.experiments.assessment import read_draft, submit_choices

        draft = read_draft(
            actor=self.student, task_id=task.public_id, question_id=question.public_id
        )
        submit_choices(
            actor=self.student,
            task_id=task.public_id,
            versions={question.public_id: draft["row_version"]},
            trace_id="test",
        )
        result = _snapshot(task)
        assert result["status"] == "NOT_SUBMITTED" and result["score"] == "0.00"
