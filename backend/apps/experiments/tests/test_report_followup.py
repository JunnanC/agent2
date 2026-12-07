from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from . import test_direct_experiment as fixtures


class TestReportFollowup(TestCase):
    setUp = fixtures.TestDirectExperiment.setUp
    _login = fixtures.TestDirectExperiment._login
    make_publication = fixtures.TestDirectExperiment.make_publication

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
