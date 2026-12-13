from datetime import timedelta
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import Mock, patch
from zipfile import ZipFile

import pytest
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.utils import timezone

from apps.accounts.tests.helpers import create_user
from apps.agents.lab_agent import (
    AnswerExplanation,
    LabDraft,
    ProgrammingAnswerExplanation,
    WordReview,
)
from apps.core.models import ObjectAsset
from apps.experiments.grades import task_grades
from apps.experiments.models import (
    AssessmentRun,
    AssessmentSection,
    ProgrammingSubmission,
    QuestionGrade,
    QuestionSubmission,
    SectionSubmission,
    TaskPublication,
    TeachingEnvironment,
)
from apps.governance.models import RuntimeAdapter
from apps.reports.assessment_review import review_word_report
from apps.reports.models import ReportSubmission
from apps.reports.word_review import WORD, document_paragraphs
from apps.workspaces.models import WorkspaceSnapshot

from .helpers import create_domain, create_enrollment


def word_file() -> bytes:
    output = BytesIO()
    with ZipFile(output, "w") as archive:
        archive.writestr(
            "[Content_Types].xml",
            (
                '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                '<Default Extension="xml" ContentType="application/xml"/></Types>'
            ),
        )
        archive.writestr(
            "word/document.xml",
            (
                f'<w:document xmlns:w="{WORD}"><w:body><w:p><w:r><w:rPr>'
                '<w:sz w:val="20"/></w:rPr><w:t>Report evidence</w:t></w:r></w:p>'
                "<w:sectPr/></w:body></w:document>"
            ),
        )
    return output.getvalue()


class TestDirectExperiment(TestCase):
    def _login(self, portal: str, email: str) -> tuple[Client, dict[str, str]]:
        from .test_workspace_assessment import WorkspaceAssessmentTests

        return WorkspaceAssessmentTests._login(self, portal, email)

    def setUp(self) -> None:
        cache.clear()
        self.owner, self.course, self.version, _rubric = create_domain(suffix="direct-experiment")
        self.enrollment = create_enrollment(self.course)
        self.student = self.enrollment.student
        type(self.enrollment).objects.filter(pk=self.enrollment.pk).update(
            activated_at=timezone.now() - timedelta(minutes=10),
        )
        self.teacher, self.teacher_headers = self._login("TEACHING", self.owner.email)
        self.student_client, self.student_headers = self._login("USER", self.student.email)
        self.course_url = f"/api/v2/teaching/courses/{self.course.public_id}"

    def make_publication(
        self, *, program: bool = False, report_max: str = "70", report_only: bool = False,
    ) -> TaskPublication:
        now = timezone.now()
        env_id = ""
        if program:
            adapter = RuntimeAdapter.objects.create(
                code="direct-local",
                name="Local Docker",
                runtime_type="CONTAINER",
                driver="DOCKER_LOCAL",
                status="ENABLED",
                config_ref="local",
                capacity_cpu_millicores=4000,
                capacity_memory_mb=4096,
            )
            response = self.teacher.post(
                self.course_url + "/lab-environments",
                {
                    "name": "Python",
                    "language": "python",
                    "image_id": self.version.image.public_id,
                    "runtime_adapter_id": adapter.public_id,
                    "memory_mb": 768,
                    "cpu_millicores": 650,
                },
                content_type="application/json",
                HTTP_IDEMPOTENCY_KEY="create-environment",
                **self.teacher_headers,
            )
            assert response.status_code == 201, response.content
            env_id = response.json()["data"]["public_id"]

        question = (
            {
                "task_type": "PROGRAMMING",
                "title": "Echo",
                "starter_code": "print(input())",
                "samples": [{"input": "open", "output": "open"}],
                "hidden_cases": [{"input": "private fixture", "output": "private fixture"}],
            }
            if program
            else {
                "task_type": "SINGLE_CHOICE",
                "title": "Select A",
                "explanation": "Release explanation",
                "options": [{"id": "a", "text": "A"}, {"id": "b", "text": "B"}],
                "correct_option_ids": ["a"],
            }
        )
        response = self.teacher.post(
            self.course_url + "/experiment-designs",
            {
                "title": "Direct experiment",
                "guidance": "Read the instructions",
                "report_requirements": "" if program else "Use 12 pt body text",
                "environment_id": env_id,
                "window_start": (now - timedelta(minutes=5)).isoformat(),
                "window_end": (now + timedelta(hours=1)).isoformat(),
                "questions": [] if report_only else [question],
                "part_maxima": {
                    "CHOICE": "0" if program or report_only else "30",
                    "PROGRAMMING": "75" if program else "0",
                    "REPORT": "0" if program else report_max,
                },
            },
            content_type="application/json",
            HTTP_IDEMPOTENCY_KEY="create-direct",
            **self.teacher_headers,
        )
        assert response.status_code == 201, response.content
        draft = response.json()["data"]
        response = self.teacher.post(
            self.course_url + f"/experiments/{draft['public_id']}/publish",
            {},  # Omission is the explicit ALL_ACTIVE contract; [] is rejected.
            content_type="application/json",
            HTTP_IF_MATCH=f'"{draft["row_version"]}"',
            HTTP_IDEMPOTENCY_KEY="publish-direct",
            **self.teacher_headers,
        )
        assert response.status_code == 201, response.content
        return TaskPublication.objects.get(public_id=draft["public_id"])

    def test_runtime_configuration_is_frozen_and_hidden_examples_are_not_in_student_data(
        self,
    ) -> None:
        publication = self.make_publication(program=True)
        task = publication.tasks.get()
        environment = TeachingEnvironment.objects.get(pk=publication.environment_id)
        TeachingEnvironment.objects.filter(pk=environment.pk).update(cpu_millicores=1300)
        assert task.resource_profile_snapshot["cpu_millicores"] == 650
        assert task.resource_profile_snapshot["memory_mb"] == 768
        data = self.student_client.get(
            f"/api/v2/tasks/{task.public_id}/assessment",
            **self.student_headers,
        )
        assert data.status_code == 200
        assert b"private fixture" not in data.content
        assert data.json()["data"]["questions"][0]["samples"] == [
            {"input": "open", "output": "open"}
        ]

    def test_ai_explains_only_the_students_current_choice_submission_after_release(self) -> None:
        other = create_enrollment(self.course, suffix="explanation-other")
        other_client, other_headers = self._login("USER", other.student.email)
        publication = self.make_publication()
        TaskPublication.objects.filter(pk=publication.pk).update(grades_published_at=timezone.now())
        question = publication.chapter_snapshots.get().task_snapshots.get()
        task = publication.tasks.get(student=self.student)
        path = f"/api/v2/tasks/{task.public_id}/questions/{question.public_id}/ai-explanation"
        section = AssessmentSection.objects.create(task=task, kind="CHOICE", status="SUBMITTED")
        for version, selected, score in [(1, ["b"], 0), (2, ["a"], 30)]:
            submission = SectionSubmission.objects.create(
                section=section, version_no=version, submitted_at=timezone.now(),
            )
            answer = QuestionSubmission.objects.create(
                submission=submission, question=question, selected_option_ids=selected,
            )
            QuestionGrade.objects.create(answer=answer, status="COMPLETED", score=score)
        AssessmentSection.objects.filter(pk=section.pk).update(current_submission=submission)
        client, headers = self.student_client, self.student_headers
        paper_path = f"/api/v2/tasks/{task.public_id}/assessment"
        with patch("apps.experiments.assessment_explanations.structured_lab_response") as model:
            question_data = client.get(paper_path, **headers).json()["data"]["questions"][0]
            assert question_data["ai_explanation_available"]
            assert other_client.post(
                path, HTTP_IDEMPOTENCY_KEY="wrong-student", **other_headers,
            ).status_code == 404
            model.assert_not_called()

            assert client.get(paper_path, **headers).json()["data"]["questions"][0][
                "ai_explanation_available"
            ]
            model.side_effect = [RuntimeError("provider failed"), AnswerExplanation(
                reason="A is correct.", next_step="Review both alternatives.",
            )]
            failed = client.post(path, HTTP_IDEMPOTENCY_KEY="model-failed", **headers)
            assert failed.status_code == 409
            assert failed.json()["error"]["detail"]["hint"] == "AI 解析暂时无法生成，请稍后重试。"
            for key in ("retry", "reopen"):
                response = client.post(path, HTTP_IDEMPOTENCY_KEY=key, **headers)
                assert response.status_code == 200, response.content
                assert response.json()["data"]["reason"] == "A is correct."
                assert response["Cache-Control"] == "private, no-store"
            assert model.call_count == 2
            data = model.call_args.kwargs["data"]
            assert data["verdict"] == "CORRECT"
            assert data["selected_options"] == ["A"]
            assert data["correct_options"] == ["A"]

    def test_ai_explains_unsubmitted_and_blank_choices_using_correct_options(self) -> None:
        publication = self.make_publication()
        TaskPublication.objects.filter(pk=publication.pk).update(grades_published_at=timezone.now())
        question = publication.chapter_snapshots.get().task_snapshots.get()
        task = publication.tasks.get(student=self.student)
        path = f"/api/v2/tasks/{task.public_id}/questions/{question.public_id}/ai-explanation"
        client, headers = self.student_client, self.student_headers
        with patch(
            "apps.experiments.assessment_explanations.structured_lab_response",
            return_value=AnswerExplanation(reason="A is correct.", next_step="Review A."),
        ) as model:
            for blank_submission in (False, True):
                if blank_submission:
                    section = AssessmentSection.objects.create(
                        task=task, kind="CHOICE", status="SUBMITTED",
                    )
                    submission = SectionSubmission.objects.create(
                        section=section, version_no=1, submitted_at=timezone.now(),
                    )
                    answer = QuestionSubmission.objects.create(
                        submission=submission, question=question, selected_option_ids=[],
                    )
                    QuestionGrade.objects.create(answer=answer, status="COMPLETED", score=0)
                    AssessmentSection.objects.filter(pk=section.pk).update(
                        current_submission=submission,
                    )
                response = client.post(
                    path, HTTP_IDEMPOTENCY_KEY=f"blank-{blank_submission}", **headers,
                )
                assert response.status_code == 200, response.content
                data = model.call_args.kwargs["data"]
                assert data["verdict"] == "UNANSWERED"
                assert data["selected_options"] == []
                assert data["correct_options"] == ["A"]
                assert data["teacher_explanation"] == "Release explanation"
                assert response.json()["data"]["solution_files"] == []
            assert model.call_count == 2

    def test_unsubmitted_program_explanation_includes_full_reference_code(self) -> None:
        publication = self.make_publication(program=True)
        TaskPublication.objects.filter(pk=publication.pk).update(grades_published_at=timezone.now())
        question = publication.chapter_snapshots.get().task_snapshots.get()
        task = publication.tasks.get(student=self.student)
        path = f"/api/v2/tasks/{task.public_id}/questions/{question.public_id}/ai-explanation"
        reference = "# reference\n" + "# explanation\n" * 1000 + "print(input())\n"
        question.marking_spec = {
            **question.marking_spec, "reference_solutions": {"python": {"main.py": reference}},
        }
        cache.set(
            f"assessment-ai-explanation:v2:{task.public_id}:{question.public_id}:question:python",
            {"reason": "Old explanation without code"},
        )
        with (
            patch("apps.experiments.assessment._question", return_value=question),
            patch(
                "apps.experiments.assessment_explanations.structured_lab_response",
                return_value=AnswerExplanation(
                    reason="Read and echo input.", next_step="Try a sample.",
                ),
            ) as model,
        ):
            paper = self.student_client.get(
                f"/api/v2/tasks/{task.public_id}/assessment", **self.student_headers,
            ).json()["data"]
            assert paper["questions"][0]["ai_explanation_available"]
            assert not paper["questions"][0]["review_code_available"]
            response = self.student_client.post(
                path, HTTP_IDEMPOTENCY_KEY="unsubmitted-reference", **self.student_headers,
            )
            assert response.status_code == 200, response.content
            result = response.json()["data"]
            assert result["solution_verified"] and result["solution_language"] == "python"
            assert result["solution_files"] == [{"path": "main.py", "content": reference}]
            data = model.call_args.kwargs["data"]
            assert "verdict" not in data and "code" not in data
            assert "private" not in str(data)
            assert "没有可用的正式作答记录" in model.call_args.kwargs["system"]
            assert self.student_client.get(
                path.removesuffix("ai-explanation") + "review-code", **self.student_headers,
            ).status_code == 409

    def test_generated_program_code_is_required_and_invalid_response_can_be_retried(self) -> None:
        publication = self.make_publication(program=True)
        TaskPublication.objects.filter(pk=publication.pk).update(grades_published_at=timezone.now())
        question = publication.chapter_snapshots.get().task_snapshots.get()
        task = publication.tasks.get(student=self.student)
        path = f"/api/v2/tasks/{task.public_id}/questions/{question.public_id}/ai-explanation"
        with patch("apps.experiments.assessment_explanations.structured_lab_response") as model:
            for index, files in enumerate((
                [], [{"path": "main.py", "content": "   "}],
                [{"path": "other.py", "content": "print(input())"}],
                [{"path": "../main.py", "content": "print(input())"}],
            )):
                model.return_value = SimpleNamespace(model_dump=lambda files=files: {
                    "reason": "Echo input.", "next_step": "Try a sample.", "solution_files": files,
                })
                response = self.student_client.post(
                    path, HTTP_IDEMPOTENCY_KEY=f"invalid-code-{index}", **self.student_headers,
                )
                assert response.status_code == 409, response.content
                assert model.call_args.args[0] is ProgrammingAnswerExplanation
            files = [
                {"path": "main.py", "content": "from helper import echo\necho()"},
                {"path": "helper.py", "content": "def echo():\n    print(input())"},
            ]
            model.return_value = ProgrammingAnswerExplanation(
                reason="Read and echo input.", next_step="Try a sample.", solution_files=files,
            )
            response = self.student_client.post(
                path, HTTP_IDEMPOTENCY_KEY="retry-with-code", **self.student_headers,
            )
            assert response.status_code == 200, response.content
            assert response.json()["data"]["solution_files"] == files
            assert not response.json()["data"]["solution_verified"]
            assert model.call_count == 5

    def test_ai_program_explanation_omits_private_cases_and_output(self) -> None:
        publication = self.make_publication(program=True)
        question = publication.chapter_snapshots.get().task_snapshots.get()
        task = publication.tasks.get()
        asset = ObjectAsset.objects.create(
            bucket="test", object_key="code", owner_type="WORKSPACE_TASK",
            owner_ref=task.public_id, purpose="SOURCE_SNAPSHOT", digest_sha256="a" * 64,
            size_bytes=1, scan_status="CLEAN",
        )
        snapshot = WorkspaceSnapshot.objects.create(
            task=task, question=question, asset=asset, version_no=1, client_seq=1,
            digest_sha256="a" * 64, saved_at=timezone.now(),
        )
        run = AssessmentRun.objects.create(
            task=task, question=question, snapshot=snapshot, mode="FINAL", status="COMPLETED",
            result_status="FAILED", stdout="private output", stderr="private debug",
            case_results=[{"passed": True}, {"passed": False, "input": "private fixture"}],
        )
        AssessmentRun.objects.create(
            task=task, question=question, snapshot=snapshot, mode="SELF_TEST", status="COMPLETED",
            result_status="PASSED",
        )
        paper_path = f"/api/v2/tasks/{task.public_id}/assessment"
        path = f"/api/v2/tasks/{task.public_id}/questions/{question.public_id}/ai-explanation"
        code_path = path.removesuffix("ai-explanation") + "review-code"
        client, headers = self.student_client, self.student_headers
        assert client.get(code_path, **headers).status_code == 409
        assert not client.get(paper_path, **headers).json()["data"]["review_only"]
        TaskPublication.objects.filter(pk=publication.pk).update(grades_published_at=timezone.now())
        paper = client.get(paper_path, **headers).json()["data"]
        assert paper["review_only"] and paper["questions"][0]["ai_explanation_available"]
        with (
            patch("apps.experiments.assessment_explanations._read_source", return_value={
                "main.py": "print('public')",
            }) as read_source,
            patch("apps.experiments.assessment_explanations.structured_lab_response", return_value=(
                ProgrammingAnswerExplanation(
                    reason="Check the input handling.", next_step="Test a public case.",
                    solution_files=[{"path": "main.py", "content": "print(input())"}],
                )
            )) as model,
        ):
            response = client.post(path, HTTP_IDEMPOTENCY_KEY="explain-failure", **headers)
            assert response.status_code == 200, response.content
            assert response.json()["data"]["solution_files"] == [
                {"path": "main.py", "content": "print(input())"},
            ]
            read_source.assert_called_once_with(run.snapshot)
            data = model.call_args.kwargs["data"]
            assert (data["verdict"], data["passed_cases"], data["total_cases"]) == ("FAILED", 1, 2)
            assert data["public_samples"] == [{"input": "open", "output": "open"}]
            assert "private" not in str(data)
            response = client.get(code_path, **headers)
            assert response.status_code == 200, response.content
            assert "private" not in response.content.decode()
            assert response.json()["data"] == {
                "files": {"main.py": "print('public')"}, "language": "python",
                "verdict": "FAILED", "passed_cases": 1, "total_cases": 2,
            }

            successful = AssessmentRun.objects.create(
                task=task, question=question, snapshot=snapshot, mode="FINAL",
                status="COMPLETED", result_status="PASSED", case_results=[{"passed": True}],
            )
            ProgrammingSubmission.objects.create(
                task=task, question=question, code_snapshot=snapshot, run=successful,
            )
            response = client.post(path, HTTP_IDEMPOTENCY_KEY="explain-success", **headers)
            assert response.status_code == 200, response.content
            assert model.call_args.kwargs["data"]["verdict"] == "PASSED"

    def test_word_review_release_and_read_only_scores(self) -> None:
        publication = self.make_publication()
        task = publication.tasks.get()
        path = f"/api/v2/tasks/{task.public_id}"
        teaching = self.course_url + f"/experiments/{publication.public_id}"
        grade_release = teaching + "/grade-release"
        client, headers = self.student_client, self.student_headers
        response = client.post(
            path + "/workspace",
            {},
            content_type="application/json",
            HTTP_IDEMPOTENCY_KEY="enter-direct",
            **headers,
        )
        assert response.status_code == 200, response.content
        invalid = client.post(
            path + "/report",
            {"file": SimpleUploadedFile("report.txt", b"txt")},
            HTTP_IDEMPOTENCY_KEY="not-word",
            **headers,
        )
        assert invalid.status_code == 409, invalid.content
        content = word_file()
        store = Mock()
        store.put_stream.return_value = SimpleNamespace(version_id="version")
        with (
            patch("apps.reports.assessment_reports.object_storage", return_value=store),
            patch("apps.reports.assessment_reports.ClamAVScanner") as scan,
        ):
            scan.return_value.scan.return_value.clean = True
            response = client.post(
                path + "/report",
                {"file": SimpleUploadedFile("report.docx", content)},
                HTTP_IDEMPOTENCY_KEY="upload-word",
                **headers,
            )
        assert response.status_code == 200, response.content
        assert document_paragraphs(content) == [
            {"paragraph": 1, "text": "Report evidence", "sizes_pt": ["10"]},
        ]
        assert (
            self.teacher.post(
                grade_release,
                {},
                HTTP_IDEMPOTENCY_KEY="too-early",
                **self.teacher_headers,
            ).status_code
            == 409
        )

        response = self.teacher.post(
            teaching + "/word-reviews",
            {},
            HTTP_IDEMPOTENCY_KEY="batch-word",
            **self.teacher_headers,
        )
        assert response.status_code == 202, response.content
        report = ReportSubmission.objects.get(task=task)
        assert report.review_status == ""
        question = publication.chapter_snapshots.get().task_snapshots.get()
        draft = client.get(
            path + f"/questions/{question.public_id}/draft", **headers,
        ).json()["data"]
        response = client.post(
            path + "/assessment/submit",
            {"choices": {question.public_id: draft["row_version"]}, "programs": {},
             "report_version": report.row_version, "confirm_incomplete": True},
            content_type="application/json", HTTP_IDEMPOTENCY_KEY="whole-word", **headers,
        )
        assert response.status_code == 200, response.content
        response = self.teacher.post(
            teaching + "/word-reviews", {}, HTTP_IDEMPOTENCY_KEY="whole-batch-word",
            **self.teacher_headers,
        )
        assert response.status_code == 202, response.content
        report.refresh_from_db()
        assert report.review_status == "QUEUED"
        with (
            patch("apps.reports.assessment_review.asset_bytes", return_value=content),
            patch(
                "apps.reports.assessment_review.structured_lab_response",
                side_effect=ValueError("AI unavailable"),
            ),
        ):
            review_word_report(report.pk, report.asset_id, report.row_version)
        report.refresh_from_db()
        assert report.review_status == "FAILED"
        before_deadline = timezone.now() - timedelta(seconds=1)
        TaskPublication.objects.filter(pk=publication.pk).update(window_end=before_deadline)
        blocked = self.teacher.post(
            grade_release,
            {},
            HTTP_IDEMPOTENCY_KEY="blocked",
            **self.teacher_headers,
        )
        assert blocked.status_code == 409, blocked.content

        response = self.teacher.post(
            teaching + "/word-reviews",
            {},
            HTTP_IDEMPOTENCY_KEY="retry-word",
            **self.teacher_headers,
        )
        assert response.status_code == 202, response.content
        report.refresh_from_db()
        suggestion = WordReview.model_validate({
            "score": "65",
            "feedback": "Check the font",
            "comments": [{"paragraph": 1, "text": "Use 12 pt"}],
        })
        with (
            patch("apps.reports.assessment_review.asset_bytes", return_value=content),
            patch(
                "apps.reports.assessment_review.structured_lab_response", return_value=suggestion
            ),
        ):
            review_word_report(report.pk, report.asset_id, report.row_version)
        report.refresh_from_db()
        assert report.review_status == "READY"
        queue_path = self.course_url + "/experiment-reports"
        queue = self.teacher.get(queue_path, **self.teacher_headers).json()["data"]["rows"]
        assert queue[0]["released_at"] is None
        hidden = client.get(path + "/report", **headers)
        assert b"Check the font" not in hidden.content
        assert hidden.json()["data"]["score"] is None
        assert client.get(path + "/published-grade", **headers).status_code == 404
        assert client.get(path + "/report/reviewed?preview=1", **headers).status_code == 404

        released_at = None
        for key in ("publish-grades", "publish-grades-again"):
            response = self.teacher.post(
                grade_release,
                {},
                HTTP_IDEMPOTENCY_KEY=key,
                **self.teacher_headers,
            )
            assert response.status_code == 200, response.content
            value = response.json()["data"]["grades_published_at"]
            assert value and (released_at is None or released_at == value)
            released_at = value
        queue = self.teacher.get(queue_path, **self.teacher_headers).json()["data"]["rows"]
        assert queue[0]["released_at"] == released_at
        detail = self.teacher.get(
            self.course_url + f"/tasks/{task.public_id}/report", **self.teacher_headers,
        ).json()["data"]
        assert detail["released_at"] == released_at
        grade = client.get(path + "/published-grade", **headers).json()["data"]
        assert grade["max_score"] == "100.00"
        assert grade["score"] == "65.00"
        assert grade["parts"][0]["status"] == "SUBMITTED"
        assert b"Release explanation" in client.get(path + "/assessment", **headers).content
        assert b"Check the font" in client.get(path + "/report", **headers).content
        analytics = self.teacher.get(
            self.course_url + "/analytics/grades",
            **self.teacher_headers,
        )
        assert analytics.status_code == 200, analytics.content
        summary = analytics.json()["data"]
        assert [row["publication_id"] for row in summary["experiments"]] == [publication.public_id]
        assert [(row["score"], row["max_score"]) for row in summary["students"]] == [(65, 100)]
        exported = self.teacher.get(
            self.course_url + "/analytics/grades/export",
            {"publication_ids": publication.public_id},
            **self.teacher_headers,
        )
        assert exported.status_code == 200, exported.content
        from base64 import b64decode

        from openpyxl import load_workbook

        workbook = load_workbook(BytesIO(b64decode(exported.json()["data"]["content_base64"])))
        assert workbook.sheetnames == ["成绩汇总", "课程实验", "学生实验明细"]
        assert workbook["学生实验明细"]["E2"].value == self.student.display_name
        assert workbook["学生实验明细"]["D2"].value == self.student.student_number

        with patch("apps.reports.assessment_views.asset_bytes", return_value=content):
            preview = client.get(path + "/report/reviewed?preview=1", **headers)
            assert preview.status_code == 200, preview.content
            assert preview["Content-Type"].startswith("text/html")
            assert "sandbox" in preview["Content-Security-Policy"]
            assert preview["Cache-Control"] == "private, no-store"
            assert "Use 12 pt" in preview.content.decode()
            assert "65.00" in preview.content.decode()
            assert "Check the font" in preview.content.decode()
            outsider = create_user(email="review-outsider@example.test", username="review-outsider")
            other_client, other_headers = self._login("USER", outsider.email)
            assert other_client.get(
                path + "/report/reviewed?preview=1", **other_headers,
            ).status_code == 404
            response = client.get(path + "/report/reviewed", **headers)
            assert response.status_code == 200, response.content if not response.streaming else ""
            with ZipFile(BytesIO(b"".join(response.streaming_content))) as archive:
                assert b"Use 12 pt" in archive.read("word/comments.xml")
                document = archive.read("word/document.xml").decode()
                assert "commentRangeStart" in document and "65.00" in document
                assert (
                    document.index("分数") < document.index("总评语") < document.index("教师签名")
                )

        edit = client.post(
            path + "/report",
            {"file": SimpleUploadedFile("redo.docx", content)},
            HTTP_IDEMPOTENCY_KEY="locked-upload",
            **headers,
        )
        assert edit.status_code == 409, edit.content
        create_enrollment(self.course, suffix="late")
        grades = self.teacher.get(teaching + "/published-grades", **self.teacher_headers).json()[
            "data"
        ]
        assert [row["should_do"] for row in grades["rows"]] == [True, False]

    def test_manual_review_after_ai_failure_and_choice_representation(self) -> None:
        publication = self.make_publication(report_max="10")
        task = publication.tasks.get()
        question = publication.chapter_snapshots.get().task_snapshots.get()
        path = f"/api/v2/tasks/{task.public_id}"
        client, headers = self.student_client, self.student_headers
        response = client.post(
            path + "/workspace", {}, content_type="application/json",
            HTTP_IDEMPOTENCY_KEY="open-manual-workspace", **headers,
        )
        assert response.status_code == 200, response.content
        draft_path = path + f"/questions/{question.public_id}/draft"
        draft = client.get(draft_path, **headers).json()["data"]
        saved = client.put(
            draft_path, {"selected_option_ids": ["a"]}, content_type="application/json",
            HTTP_IF_MATCH=f'"{draft["row_version"]}"', **headers,
        )
        assert saved.status_code == 200, saved.content
        receipt = client.post(
            path + "/sections/choice/submissions",
            {"versions": {question.public_id: saved.json()["data"]["row_version"]}},
            content_type="application/json", HTTP_IDEMPOTENCY_KEY="choice-direct", **headers,
        )
        assert receipt.status_code == 201, receipt.content
        assert receipt.json()["data"]["part"]["score"] is None
        assert task_grades([task], student=True)[task.pk]["parts"][0]["score"] is None

        content = word_file()
        asset = ObjectAsset.objects.create(
            bucket="test", object_key="manual-report", owner_type="ASSESSMENT_REPORT",
            owner_ref=task.public_id, purpose="ASSESSMENT_REPORT", original_name="manual.docx",
            digest_sha256="a" * 64, size_bytes=len(content), scan_status="CLEAN",
        )
        report = ReportSubmission.objects.create(
            task=task, asset=asset, submitted_at=timezone.now(), review_status="FAILED",
        )
        response = client.post(
            path + "/assessment/submit",
            {"choices": {question.public_id: saved.json()["data"]["row_version"]},
             "programs": {}, "report_version": report.row_version, "confirm_incomplete": False},
            content_type="application/json", HTTP_IDEMPOTENCY_KEY="whole-manual", **headers,
        )
        assert response.status_code == 200, response.content
        with patch("apps.reports.assessment_reports.asset_bytes", return_value=content):
            response = self.teacher.post(
                self.course_url + f"/tasks/{task.public_id}/report",
                {"score": "2", "feedback": "Reviewed by teacher",
                 "comments": [{"paragraph": 1, "text": "Check the format"}]},
                content_type="application/json", HTTP_IF_MATCH=f'"{report.row_version}"',
                HTTP_IDEMPOTENCY_KEY="manual-report-grade", **self.teacher_headers,
            )
        assert response.status_code == 200, response.content
        assert response.json()["data"]["score"] == "2.00"
        assert client.get(path + "/report", **headers).json()["data"]["feedback"] == ""
        before = self.teacher.get(self.course_url + "/tasks", **self.teacher_headers).json()["data"]
        assert before[0]["score"] is None

        TaskPublication.objects.filter(pk=publication.pk).update(window_end=timezone.now())
        release = self.teacher.post(
            self.course_url + f"/experiments/{publication.public_id}/grade-release",
            {}, HTTP_IDEMPOTENCY_KEY="release-32-of-40", **self.teacher_headers,
        )
        assert release.status_code == 200, release.content
        tasks = self.teacher.get(self.course_url + "/tasks", **self.teacher_headers).json()["data"]
        progress = self.teacher.get(self.course_url + "/progress", **self.teacher_headers).json()
        student = client.get(path + "/published-grade", **headers).json()["data"]
        for row in (tasks[0], progress["data"]["experiments"][0]["students"][0], student):
            assert (row["score"], row["max_score"]) == ("32.00", "40.00")
        assert [(part["score"], part["max_score"]) for part in tasks[0]["parts"]] == [
            ("30.00", "30.00"), ("2.00", "10.00"),
        ]

    def test_draft_chapter_and_template_removal_round_trip(self) -> None:
        from apps.courses.models import Chapter
        from apps.courses.tests.helpers import create_draft_course

        chapter = Chapter.objects.create(course=self.course, title="排序", position=1)
        other = create_draft_course(self.owner, code="OTHER-DIRECT")
        foreign = Chapter.objects.create(course=other, title="其他", position=1)
        now = timezone.now()
        body = {
            "title": "草稿",
            "window_start": now.isoformat(),
            "window_end": (now + timedelta(hours=1)).isoformat(),
            "questions": [],
            "part_maxima": {"CHOICE": "0", "PROGRAMMING": "0", "REPORT": "100"},
            "course_chapter_id": chapter.public_id,
        }
        response = self.teacher.post(
            self.course_url + "/experiment-designs",
            body,
            content_type="application/json",
            HTTP_IDEMPOTENCY_KEY="draft-chapter",
            **self.teacher_headers,
        )
        assert response.status_code == 201, response.content
        saved = response.json()["data"]
        publication = TaskPublication.objects.get(public_id=saved["public_id"])
        assert publication.course_chapter == chapter

        path = self.course_url + "/experiment-designs/" + publication.public_id
        assert (
            self.teacher.get(path, **self.teacher_headers).json()["data"]["course_chapter_id"]
            == chapter.public_id
        )
        asset = ObjectAsset.objects.create(
            bucket="reports",
            object_key="draft-template.docx",
            original_name="模板.docx",
            size_bytes=10,
            digest_sha256="a" * 64,
            owner_type="USER",
            owner_ref=self.owner.public_id,
            purpose="REPORT_TEMPLATE",
        )
        TaskPublication.objects.filter(pk=publication.pk).update(report_template_asset=asset)
        with patch("apps.reports.assessment_reports._retire") as retire:
            response = self.teacher.patch(
                path,
                {**body, "remove_report_template": True},
                content_type="application/json",
                HTTP_IF_MATCH=f'"{publication.row_version}"',
                HTTP_IDEMPOTENCY_KEY="remove-draft-template",
                **self.teacher_headers,
            )
        assert response.status_code == 200, response.content
        publication.refresh_from_db()
        assert publication.report_template_asset is None
        retire.assert_called_once()
        response = self.teacher.patch(
            path,
            {**body, "course_chapter_id": foreign.public_id},
            content_type="application/json",
            HTTP_IF_MATCH=f'"{publication.row_version}"',
            HTTP_IDEMPOTENCY_KEY="foreign-draft-chapter",
            **self.teacher_headers,
        )
        assert response.status_code == 409, response.content
        publication.refresh_from_db()
        assert publication.course_chapter == chapter

    def test_ai_multiple_choice_draft_preserves_all_answers_through_publication(self) -> None:
        environment_id = self.make_publication(program=True).environment.public_id
        multi = {
            "task_type": "MULTIPLE_CHOICE", "title": "稳定排序算法",
            "description": "下列哪些排序算法是稳定的？",
            "options": ["插入排序", "快速排序", "冒泡排序"],
            "correct_indices": [0, 2],
            "explanation": "本题为多选，正确答案为插入排序和冒泡排序。",
        }
        single = {
            "task_type": "SINGLE_CHOICE", "title": "快速排序思想",
            "description": "快速排序主要使用什么思想？",
            "options": ["分治", "贪心"], "correct_indices": [0],
            "explanation": "本题为单选，快速排序使用分治思想。",
        }
        draft_data = {
            "guidance": "完成排序练习。", "report_requirements": "",
            "questions": [multi],
            "programming_questions": [{
                "title": "求和", "description": "读取两个整数并输出其和。",
                "explanation": "将两个整数相加。", "starter_code": "",
                "samples": [{"input": "1 2", "output": "3"}],
                "hidden_cases": [{"input": "-1 4", "output": "3"}],
            }],
        }
        with patch("apps.agents.lab_agent.structured_lab_response") as model:
            model.return_value = LabDraft.model_validate(draft_data)
            response = self.teacher.post(
                self.course_url + "/experiment-designs/suggest",
                {"purpose": "生成1道多选题和1道编程题", "language": "python",
                 "choice_count": 1, "programming_count": 1},
                content_type="application/json", HTTP_IDEMPOTENCY_KEY="suggest-multiple",
                **self.teacher_headers,
            )
            assert response.status_code == 200, response.content
            questions = response.json()["data"]["questions"]
            assert [q["task_type"] for q in questions] == ["MULTIPLE_CHOICE", "PROGRAMMING"]
            assert questions[0]["correct_option_ids"] == ["0", "2"]
            assert questions[0]["explanation"] == multi["explanation"]
            assert questions[1]["hidden_cases"] == draft_data["programming_questions"][0][
                "hidden_cases"
            ]

            draft_data["questions"].append(single)
            model.return_value = LabDraft.model_validate(draft_data)
            response = self.teacher.post(
                self.course_url + "/experiment-designs/suggest",
                {"purpose": "再生成一道单选和一道多选，保留编程题", "language": "python",
                 "choice_count": 2, "programming_count": 1,
                 "history": ["生成1道多选题和1道编程题"]},
                content_type="application/json", HTTP_IDEMPOTENCY_KEY="suggest-mixed",
                **self.teacher_headers,
            )
            assert response.status_code == 200, response.content
            draft = response.json()["data"]
            assert [q["task_type"] for q in draft["questions"]] == [
                "MULTIPLE_CHOICE", "SINGLE_CHOICE", "PROGRAMMING",
            ]
            assert draft["questions"][1]["correct_option_ids"] == ["0"]
            assert model.call_args.kwargs["data"]["history"] == ["生成1道多选题和1道编程题"]

        now = timezone.now()
        response = self.teacher.post(
            self.course_url + "/experiment-designs",
            {**draft, "title": "AI 排序练习", "environment_id": environment_id,
             "window_start": (now - timedelta(minutes=1)).isoformat(),
             "window_end": (now + timedelta(hours=1)).isoformat(),
             "part_maxima": {"CHOICE": "40", "PROGRAMMING": "60", "REPORT": "0"}},
            content_type="application/json", HTTP_IDEMPOTENCY_KEY="save-ai-mixed-draft",
            **self.teacher_headers,
        )
        assert response.status_code == 201, response.content
        saved = response.json()["data"]
        response = self.teacher.post(
            self.course_url + f"/experiments/{saved['public_id']}/publish",
            {}, content_type="application/json", HTTP_IF_MATCH=f'"{saved["row_version"]}"',
            HTTP_IDEMPOTENCY_KEY="publish-ai-mixed-draft", **self.teacher_headers,
        )
        assert response.status_code == 201, response.content
        publication = TaskPublication.objects.get(public_id=saved["public_id"])
        snapshots = list(publication.chapter_snapshots.get().task_snapshots.order_by("sort_order"))
        for snapshot, expected in zip(snapshots[:2], draft["questions"][:2], strict=True):
            assert snapshot.task_type == expected["task_type"]
            assert snapshot.marking_spec["correct_option_ids"] == expected["correct_option_ids"]
            assert snapshot.marking_spec["explanation"] == expected["explanation"]
        task = publication.tasks.get(student=self.student)
        response = self.student_client.get(
            f"/api/v2/tasks/{task.public_id}/assessment", **self.student_headers,
        )
        assert response.status_code == 200, response.content
        assert [q["task_type"] for q in response.json()["data"]["questions"]] == [
            "MULTIPLE_CHOICE", "SINGLE_CHOICE", "PROGRAMMING",
        ]

    def test_teacher_extension_queue_supports_rejection_and_approval(self) -> None:
        publication = self.make_publication()
        task = publication.tasks.get(student=self.student)
        deadline = task.effective_deadline + timedelta(days=1)
        path = self.course_url + "/extension-requests"
        for decision in ("REJECT", "APPROVE"):
            response = self.student_client.post(
                f"/api/v2/tasks/{task.public_id}/extension-requests",
                {"requested_deadline": deadline.isoformat(), "reason": "需要补充运行结果"},
                content_type="application/json", HTTP_IDEMPOTENCY_KEY="request-" + decision,
                **self.student_headers,
            )
            assert response.status_code == 201, response.content
            request = response.json()["data"]
            response = self.teacher.get(path + "?status=PENDING", **self.teacher_headers)
            assert response.status_code == 200, response.content
            row = response.json()["data"][0]
            assert row["public_id"] == request["public_id"]
            assert row["student_name"] == self.student.display_name
            assert row["student_number"] == (self.student.student_number or "")
            assert row["publication_title"] == publication.title
            assert row["created_at"]
            original = task.effective_deadline
            response = self.teacher.post(
                path + f"/{row['public_id']}/decide",
                {"decision": decision, "reason": "已核实"}, content_type="application/json",
                HTTP_IF_MATCH=f'"{row["row_version"]}"',
                HTTP_IDEMPOTENCY_KEY="decide-" + decision, **self.teacher_headers,
            )
            assert response.status_code == 200, response.content
            assert response.json()["data"]["status"] == (
                "APPROVED" if decision == "APPROVE" else "REJECTED"
            )
            assert self.teacher.get(path + "?status=PENDING", **self.teacher_headers).json()[
                "data"
            ] == []
            task.refresh_from_db()
            assert task.effective_deadline == (deadline if decision == "APPROVE" else original)
        response = self.student_client.get(
            f"/api/v2/tasks/{task.public_id}/extensions", **self.student_headers,
        )
        assert response.status_code == 200, response.content
        assert response.json()["data"][0]["status"] == "APPROVED"

    def test_stale_unpublished_design_cannot_overwrite_newer_saved_content(self) -> None:
        now = timezone.now()
        body = {
            "title": "并发草稿", "guidance": "原指导", "report_requirements": "",
            "window_start": now.isoformat(), "window_end": (now + timedelta(hours=1)).isoformat(),
            "part_maxima": {"CHOICE": "10", "PROGRAMMING": "0", "REPORT": "0"},
            "questions": [{"task_type": "SINGLE_CHOICE", "title": "选择题",
                           "options": [{"id": "A", "text": "选项一"},
                                       {"id": "B", "text": "选项二"}],
                           "correct_option_ids": ["A"]}],
        }
        response = self.teacher.post(
            self.course_url + "/experiment-designs", body, content_type="application/json",
            HTTP_IDEMPOTENCY_KEY="concurrency-draft", **self.teacher_headers,
        )
        assert response.status_code == 201, response.content
        saved = response.json()["data"]
        path = self.course_url + "/experiment-designs/" + saved["public_id"]
        for index, expected in ((1, 200), (2, 412)):
            response = self.teacher.patch(
                path, {**body, "guidance": f"窗口{index}的新指导"}, content_type="application/json",
                HTTP_IF_MATCH=f'"{saved["row_version"]}"',
                HTTP_IDEMPOTENCY_KEY=f"concurrency-window-{index}", **self.teacher_headers,
            )
            assert response.status_code == expected, response.content
        current = self.teacher.get(path, **self.teacher_headers).json()["data"]
        assert current["status"] == "DRAFT"
        assert current["design"]["guidance"] == "窗口1的新指导"

    def test_ai_draft_rejects_private_guidance_and_keeps_safe_public_samples(self) -> None:
        draft_data = {
            "guidance": "公开输入 1 2 输出 3；隐藏用例 -1 4 → 3",
            "report_requirements": "",
            "programming_questions": [{
                "title": "求和", "description": "读取两个整数并输出其和。",
                "explanation": "将两个整数相加。", "starter_code": "",
                "samples": [{"input": "1 2", "output": "3"}],
                "hidden_cases": [{"input": "-1 4", "output": "3"}],
            }],
        }
        with patch("apps.agents.lab_agent.structured_lab_response") as model:
            model.return_value = LabDraft.model_validate(draft_data)
            request = {
                "purpose": "公开输入 1 2 预期 3，隐藏输入 -1 4 预期 3",
                "language": "python", "choice_count": 0, "programming_count": 1,
            }
            path = self.course_url + "/experiment-designs/suggest"
            blocked = self.teacher.post(
                path, request, content_type="application/json",
                HTTP_IDEMPOTENCY_KEY="leaky-ai-draft", **self.teacher_headers,
            )
            assert blocked.status_code == 409, blocked.content
            assert blocked.json()["error"]["detail"]["student_content"] == "hidden_case_leak"
            assert b"-1 4" not in blocked.content
            draft_data["guidance"] = "公开输入 1 2 输出 3；计算整数之和。"
            model.return_value = LabDraft.model_validate(draft_data)
            response = self.teacher.post(
                path, request, content_type="application/json",
                HTTP_IDEMPOTENCY_KEY="safe-ai-draft", **self.teacher_headers,
            )
            assert response.status_code == 200, response.content
            assert response.json()["data"]["guidance"] == draft_data["guidance"]
            assert response.json()["data"]["questions"][0]["hidden_cases"] == [
                {"input": "-1 4", "output": "3"},
            ]

    def test_choice_answer_leak_is_blocked_at_generation_save_and_legacy_publish(self) -> None:
        draft_data = {
            "guidance": "每题4个选项，正确答案均为A、B", "report_requirements": "",
            "questions": [{
                "task_type": "MULTIPLE_CHOICE", "title": "稳定排序",
                "description": "哪些排序是稳定的？", "options": ["插入", "冒泡", "快速", "堆"],
                "correct_indices": [0, 1], "explanation": "正确答案为 A、B。",
            }],
        }
        with patch("apps.agents.lab_agent.structured_lab_response") as model:
            model.return_value = LabDraft.model_validate(draft_data)
            blocked = self.teacher.post(
                self.course_url + "/experiment-designs/suggest",
                {"purpose": "正确答案均为AB", "choice_count": 1, "programming_count": 0},
                content_type="application/json", HTTP_IDEMPOTENCY_KEY="choice-leaky-ai",
                **self.teacher_headers,
            )
            assert blocked.status_code == 409, blocked.content
            assert blocked.json()["error"]["detail"]["student_content"] == "choice_answer_leak"
            draft_data["guidance"] = "请选择所有稳定排序算法。"
            model.return_value = LabDraft.model_validate(draft_data)
            response = self.teacher.post(
                self.course_url + "/experiment-designs/suggest",
                {"purpose": "正确答案均为AB", "choice_count": 1, "programming_count": 0},
                content_type="application/json", HTTP_IDEMPOTENCY_KEY="choice-safe-ai",
                **self.teacher_headers,
            )
            assert response.status_code == 200, response.content
            draft = response.json()["data"]
            assert draft["questions"][0]["correct_option_ids"] == ["0", "1"]
            assert draft["questions"][0]["explanation"] == "正确答案为 A、B。"
        now = timezone.now()
        body = {**draft, "title": "排序练习", "guidance": "正确答案均为A、B",
                "window_start": (now - timedelta(minutes=1)).isoformat(),
                "window_end": (now + timedelta(hours=1)).isoformat(),
                "part_maxima": {"CHOICE": "100", "PROGRAMMING": "0", "REPORT": "0"}}
        path = self.course_url + "/experiment-designs"
        blocked = self.teacher.post(
            path, body, content_type="application/json",
            HTTP_IDEMPOTENCY_KEY="choice-leaky-save", **self.teacher_headers,
        )
        assert blocked.status_code == 409, blocked.content
        body["guidance"] = draft["guidance"]
        saved = self.teacher.post(path, body, content_type="application/json",
                                  HTTP_IDEMPOTENCY_KEY="choice-safe-save", **self.teacher_headers)
        assert saved.status_code == 201, saved.content
        publication = TaskPublication.objects.get(public_id=saved.json()["data"]["public_id"])
        changed = self.teacher.patch(
            path + "/" + publication.public_id, {**body, "guidance": "正确答案均为A、B"},
            content_type="application/json", HTTP_IF_MATCH=f'"{publication.row_version}"',
            HTTP_IDEMPOTENCY_KEY="choice-leaky-update", **self.teacher_headers,
        )
        assert changed.status_code == 409, changed.content
        TaskPublication.objects.filter(pk=publication.pk).update(experiment_spec={
            **publication.experiment_spec, "guidance": "正确答案均为A、B",
        })
        blocked = self.teacher.post(
            self.course_url + f"/experiments/{publication.public_id}/publish",
            {}, content_type="application/json", HTTP_IF_MATCH=f'"{publication.row_version}"',
            HTTP_IDEMPOTENCY_KEY="choice-leaky-legacy-publish", **self.teacher_headers,
        )
        assert blocked.status_code == 409, blocked.content
        assert blocked.json()["error"]["detail"]["student_content"] == "choice_answer_leak"
        publication.refresh_from_db()
        assert publication.status == "DRAFT" and not publication.tasks.exists()

    def test_repeated_ai_generation_never_publishes_known_choice_answer_pattern(self) -> None:
        safe = {
            "guidance": "请选择所有稳定排序算法。", "report_requirements": "",
            "questions": [{
                "task_type": "MULTIPLE_CHOICE", "title": "稳定排序",
                "description": "选择所有稳定排序算法。", "options": ["插入", "冒泡", "快速"],
                "correct_indices": [0, 1], "explanation": "根据排序定义判断。",
            }],
        }
        leaky = {**safe, "guidance": "正确答案均为A、B"}
        path = self.course_url + "/experiment-designs/suggest"
        with patch("apps.agents.lab_agent.structured_lab_response") as model:
            for index, draft_data in enumerate((leaky, safe, leaky), 1):
                model.return_value = LabDraft.model_validate(draft_data)
                response = self.teacher.post(
                    path, {"purpose": "生成多选题", "choice_count": 1, "programming_count": 0},
                    content_type="application/json", HTTP_IDEMPOTENCY_KEY=f"repeat-choice-{index}",
                    **self.teacher_headers,
                )
                assert response.status_code == (
                    200 if draft_data is safe else 409
                ), response.content
                if draft_data is safe:
                    assert response.json()["data"]["questions"][0]["correct_option_ids"] == [
                        "0", "1",
                    ]

    def test_save_and_publish_guard_private_data_in_existing_drafts(self) -> None:
        publication = self.make_publication(program=True, report_max="0")
        TaskPublication.objects.filter(pk=publication.pk).update(status="DRAFT")
        publication.refresh_from_db()
        now = timezone.now()
        body = {
            "title": "求和", "guidance": "隐藏输入 -1 4 → 3",
            "environment_id": publication.environment.public_id,
            "window_start": now.isoformat(),
            "window_end": (now + timedelta(hours=1)).isoformat(),
            "part_maxima": {"CHOICE": "0", "PROGRAMMING": "100", "REPORT": "0"},
            "questions": [{
                "task_type": "PROGRAMMING", "title": "求和", "description": "相加。",
                "samples": [{"input": "1 2", "output": "3"}],
                "hidden_cases": [{"input": "-1 4", "output": "3"}],
            }],
        }
        path = self.course_url + "/experiment-designs"
        for suffix in ("", "/" + publication.public_id):
            response = getattr(self.teacher, "patch" if suffix else "post")(
                path + suffix, body, content_type="application/json",
                HTTP_IF_MATCH=f'"{publication.row_version}"',
                HTTP_IDEMPOTENCY_KEY="leaky-draft" + suffix,
                **self.teacher_headers,
            )
            assert response.status_code == 409, response.content
            assert response.json()["error"]["detail"]["student_content"] == "hidden_case_leak"
        body["guidance"] = "公开输入 1 2 输出 3。"
        saved = self.teacher.patch(
            path + "/" + publication.public_id, body, content_type="application/json",
            HTTP_IF_MATCH=f'"{publication.row_version}"',
            HTTP_IDEMPOTENCY_KEY="safe-draft", **self.teacher_headers,
        )
        assert saved.status_code == 200, saved.content
        publication.refresh_from_db()
        # Simulate a draft saved before the privacy guard was deployed.
        spec = {**publication.experiment_spec, "guidance": "隐藏输入 -1 4 → 3"}
        TaskPublication.objects.filter(pk=publication.pk).update(experiment_spec=spec)
        before = publication.tasks.count()
        response = self.teacher.post(
            self.course_url + f"/experiments/{publication.public_id}/publish",
            {}, content_type="application/json",
            HTTP_IF_MATCH=f'"{publication.row_version}"',
            HTTP_IDEMPOTENCY_KEY="publish-leaky-legacy-draft", **self.teacher_headers,
        )
        assert response.status_code == 409, response.content
        assert response.json()["error"]["detail"]["student_content"] == "hidden_case_leak"
        publication.refresh_from_db()
        assert publication.status == "DRAFT" and publication.tasks.count() == before


@pytest.fixture(autouse=True)
def isolated_legacy_semantic_review():
    # These legacy tests use artificial stems to isolate constraints/privacy.
    # R12 tests separately exercise the real semantic gate with explicit reviews.
    with patch('apps.experiments.design_views.semantic_errors', return_value=[]):
        yield
