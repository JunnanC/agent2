from base64 import b64decode
from datetime import timedelta
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone
from openpyxl import load_workbook

from apps.core.models import ObjectAsset
from apps.experiments.grade_release import _snapshot
from apps.experiments.models import AssessmentRun, AssessmentSession, CodeDraft, TaskPublication
from apps.reports.models import ReportSubmission
from apps.workspaces.models import WorkspaceSnapshot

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
        listing = self.student_client.get(self.path, **self.student_headers).json()["data"]
        assert listing["submitted_at"]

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
        assert data["parts"][0]["status"] == "SUBMITTED"
        from apps.experiments.assessment_parts import grant_redo, part_scores

        ended = timezone.now() - timedelta(minutes=1)
        TaskPublication.objects.filter(pk=task.publication_id).update(window_end=ended)
        task.refresh_from_db()
        from apps.core.errors import StateConflict
        with self.assertRaises(StateConflict):
            grant_redo(task=task, actor=self.owner, part="PROGRAMMING",
                       redo_until=timezone.now() + timedelta(days=1), reason="补做未通过题目")
        task.refresh_from_db()
        assert next(part for part in part_scores(task) if part["kind"] == "PROGRAMMING")[
            "status"
        ] == "SUBMITTED"
        assert CodeDraft.objects.get(task=task).files == draft["files"]

    def test_graded_report_can_be_ai_reviewed_and_manually_scored_grade_released_early(self):
        from apps.agents.lab_agent import WordReview
        from apps.experiments.grade_release import release_grades, release_status
        from apps.reports.assessment_review import request_reviews, review_word_report

        publication, task, question = self.prepare()
        asset = ObjectAsset.objects.create(
            bucket="test", object_key="graded-report", owner_type="ASSESSMENT_REPORT",
            owner_ref=task.public_id, purpose="ASSESSMENT_REPORT", digest_sha256="b" * 64,
            size_bytes=100, status="ACTIVE", scan_status="CLEAN",
        )
        report = ReportSubmission.objects.create(
            task=task, asset=asset, submitted_at=timezone.now(), status="GRADED",
            score="12.00", feedback="人工评语", graded_by=self.owner,
        )
        draft = self.student_client.get(
            self.path + f"/questions/{question.public_id}/draft", **self.student_headers,
        ).json()["data"]
        assert self.post("/assessment/submit", {
            "choices": {question.public_id: draft["row_version"]}, "programs": {},
            "report_version": report.row_version, "confirm_incomplete": True,
        }, "graded-report-hand-in").status_code == 200
        with patch(
            "apps.reports.assessment_review._queue",
        ) as queue, self.captureOnCommitCallbacks(execute=True):
            result = request_reviews(publication)
        assert result["queued"] == 1 and queue.called
        report.refresh_from_db()
        with patch("apps.reports.assessment_review.asset_bytes", return_value=word_file()), patch(
            "apps.reports.assessment_review.structured_lab_response",
            return_value=WordReview(score="50", feedback="AI 建议", comments=[]),
        ):
            review_word_report(report.pk, report.asset_id, report.row_version)
        report.refresh_from_db()
        assert report.review_status == "READY" and report.status == "GRADED"
        assert str(report.score) == "12.00" and report.feedback == "人工评语"

        # A manual release takes effect immediately even before the scheduled deadline.
        analytics_url = self.course_url + "/analytics/grades"
        before = self.teacher.get(analytics_url, **self.teacher_headers).json()["data"]
        assert before["experiments"] == []
        assert publication.window_end > timezone.now()
        assert release_status(publication)["submission_closed"]
        released = release_grades(publication, actor=self.owner)
        assert released["grades_published_at"]
        report.refresh_from_db()
        assert str(report.score) == "12.00" and report.feedback == "人工评语"
        after = self.teacher.get(analytics_url, **self.teacher_headers).json()["data"]
        assert [row["publication_id"] for row in after["experiments"]] == [publication.public_id]
        assert after["students"][0]["score"] == 12
        assert after["results"][0]["task_id"] == task.public_id
        exported = self.teacher.get(
            analytics_url + "/export", {"publication_ids": publication.public_id},
            **self.teacher_headers,
        )
        assert exported.status_code == 200
        data = exported.json()["data"]
        assert data["filename"].endswith(".xlsx")
        workbook = load_workbook(BytesIO(b64decode(data["content_base64"])))
        assert workbook.sheetnames == ["成绩汇总", "课程实验", "学生实验明细"]
        assert workbook["课程实验"]["B5"].value == publication.title
        detail = workbook["学生实验明细"]
        assert detail["B2"].value == publication.title
        assert detail["C2"].value == self.student.public_id
        assert detail["D2"].value == self.student.student_number
        assert detail["E2"].value == self.student.display_name
        assert detail["G2"].value == 12

    def test_hidden_case_details_are_in_the_frozen_teacher_answer_only(self):
        from apps.experiments.assessment_review_views import teacher_case_results

        _, task, question = self.prepare(program=True)
        rows = [{"number": 2, "passed": False, "actual_output": "wrong"}]
        enriched = teacher_case_results(question, rows)
        assert enriched[0]["input"] == "private fixture"
        assert enriched[0]["expected_output"] == "private fixture"
        assert enriched[0]["hidden"] and enriched[0]["actual_output"] == "wrong"
        paper = self.student_client.get(self.path + "/assessment", **self.student_headers)
        assert b"private fixture" not in paper.content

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

    def test_report_only_extension_keeps_the_workbench_editable(self):
        self.check_report_only_extension(entered=True)

    def test_report_only_extension_allows_entering_for_the_first_time(self):
        self.check_report_only_extension(entered=False)

    def test_choice_and_report_extension_allows_entering_for_the_first_time(self):
        self.check_report_only_extension(entered=False, report_only=False)

    def check_report_only_extension(self, *, entered, report_only=True):
        publication = self.make_publication(report_only=report_only)
        task = publication.tasks.get()
        self.path = f"/api/v2/tasks/{task.public_id}"
        if entered:
            assert self.post("/workspace", {}, "enter-report-only").status_code == 200
        ended = timezone.now() - timedelta(minutes=1)
        future = timezone.now() + timedelta(days=1)
        TaskPublication.objects.filter(pk=publication.pk).update(window_end=ended, status="CLOSED")
        type(task).objects.filter(pk=task.pk).update(effective_deadline=future)

        response = self.student_client.get(self.path + "/assessment", **self.student_headers)
        assert response.status_code == 200, response.content
        data = response.json()["data"]
        assert all(part["editable"] for part in data["parts"])
        assert all(section["editable"] for section in data["sections"])
        assert not data["review_only"]
        assert self.post("/workspace", {}, "enter-extended-report-only").status_code == 200
        assert AssessmentSession.objects.filter(task=task).exists()
        report = self.student_client.get(self.path + "/report", **self.student_headers)
        assert report.status_code == 200, report.content
        assert report.json()["data"]["editable"]

    def test_teacher_results_belong_to_the_code_frozen_at_overall_submission(self):
        self.check_frozen_code_results(edit_code=True)

    def test_teacher_can_still_see_results_for_the_submitted_code_version(self):
        self.check_frozen_code_results(edit_code=False)

    def test_teacher_results_do_not_come_from_a_different_language(self):
        self.check_frozen_code_results(edit_code=False, run_language="c")

    def check_frozen_code_results(self, *, edit_code, run_language="python"):
        _, task, question = self.prepare(program=True)
        draft_path = self.path + f"/questions/{question.public_id}/code/python"
        draft = self.student_client.get(draft_path, **self.student_headers).json()["data"]
        asset = ObjectAsset.objects.create(
            bucket="test", object_key="old-code", owner_type="WORKSPACE_TASK",
            owner_ref=task.public_id, purpose="SOURCE_SNAPSHOT", digest_sha256="a" * 64,
            size_bytes=1, scan_status="CLEAN",
        )
        snapshot = WorkspaceSnapshot.objects.create(
            task=task, question=question, asset=asset, version_no=1, client_seq=1,
            digest_sha256="a" * 64, saved_at=timezone.now(), language=run_language,
        )
        results = [{"number": 1, "passed": False, "actual_output": "old code output"}]
        AssessmentRun.objects.create(
            task=task, question=question, snapshot=snapshot, mode="FINAL", status="COMPLETED",
            result_status="FAILED", draft_version=draft["row_version"], case_results=results,
        )
        version = draft["row_version"]
        files = draft["files"]
        if edit_code:
            files = {"main.py": "print('new code')"}
            saved = self.student_client.put(
                draft_path, {"files": files}, content_type="application/json",
                HTTP_IF_MATCH=f'"{version}"', **self.student_headers,
            )
            assert saved.status_code == 200, saved.content
            version = saved.json()["data"]["row_version"]
        body = {
            "choices": {}, "programs": {
                question.public_id: {"language": "python", "row_version": version},
            }, "report_version": None, "confirm_incomplete": True,
        }
        assert self.post("/assessment/submit", body, "changed-code").status_code == 200
        response = self.teacher.get(self.teaching + "/assessment", **self.teacher_headers)
        assert response.status_code == 200, response.content
        data = response.json()["data"]
        assert data["sources"][0]["files"] == files
        expected = results if not edit_code and run_language == "python" else []
        actual = data["sections"][0]["questions"][0]["case_results"]
        assert [{key: row[key] for key in results[0]} for row in actual] == expected
