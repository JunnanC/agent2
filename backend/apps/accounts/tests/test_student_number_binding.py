from io import StringIO
from unittest.mock import patch

from django.test import Client, TestCase

from apps.accounts.errors import AccountAlreadyExists
from apps.accounts.models import User
from apps.accounts.registration import start_registration
from apps.accounts.services import ActorContext, authenticate_credentials, create_user
from apps.accounts.tests.helpers import create_user as make_user
from apps.accounts.tests.helpers import grant_teacher
from apps.core.models import AuditLog
from apps.courses.content_services import execute_import, precheck_import
from apps.courses.models import Enrollment
from apps.courses.services import ActorContext as CourseContext
from apps.courses.services import publish_course
from apps.courses.tests.helpers import create_draft_course, create_teacher

HEADERS = {
    "HTTP_X_PORTAL": "USER",
    "HTTP_X_PROXY_CONTEXT": "ingress-v1",
    "REMOTE_ADDR": "127.0.0.1",
}


class StudentNumberBindingTests(TestCase):
    def setUp(self):
        self.student = make_user(username="student-login")
        self.client = Client(enforce_csrf_checks=True)
        self.client.get("/api/v2/auth/csrf", **HEADERS)
        with (
            patch("apps.accounts.views.check_login_rate_limit"),
            patch("apps.accounts.views.clear_login_rate_limit"),
        ):
            response = self.client.post(
                "/api/v2/auth/login",
                {"identifier": self.student.username, "password": "ValidPassword!234"},
                content_type="application/json",
                HTTP_X_CSRFTOKEN=self.client.cookies["csrftoken"].value,
                **HEADERS,
            )
        assert response.status_code == 200
        self.version = response.json()["data"]["row_version"]

    def save(self, values, *, version=None, csrf=True, headers=None):
        return self.client.patch(
            "/api/v2/me",
            {"display_name": "学生", **values},
            content_type="application/json",
            HTTP_IF_MATCH=f'"{version or self.version}"',
            **({"HTTP_X_CSRFTOKEN": self.client.cookies["csrftoken"].value} if csrf else {}),
            **(headers or HEADERS),
        )

    def test_bind_normalizes_preserves_zeroes_and_login_and_audit(self):
        response = self.save({"student_number": " 00Ab_12 "})
        assert response.status_code == 200
        assert response.json()["data"]["student_number"] == "00ab_12"
        profile = self.client.get("/api/v2/me", **HEADERS).json()["data"]
        assert profile["student_number"] == "00ab_12"
        assert authenticate_credentials("00AB_12", "ValidPassword!234").pk == self.student.pk
        assert AuditLog.objects.filter(
            action="account.profile.update", target_ref=self.student.public_id
        ).exists()

    def test_invalid_values_do_not_partially_update_profile(self):
        for number in ("", None, "12", "a" * 33, "20 2601", "学号123", "abc@edu"):
            with self.subTest(number=number):
                assert self.save({"student_number": number}).status_code == 400
                self.student.refresh_from_db()
                assert self.student.student_number is None
                assert self.student.display_name == "Test User"

    def test_duplicate_number_and_other_username_are_rejected(self):
        other = make_user(email="other@example.edu", username="2026002")
        User.objects.filter(pk=other.pk).update(student_number="2026001")
        for number in ("2026001", "2026002"):
            response = self.save({"student_number": number})
            assert response.status_code == 409
            assert response.json()["error"]["code"] == "STUDENT_NUMBER_ALREADY_USED"
        self.student.refresh_from_db()
        assert self.student.student_number is None and self.student.display_name == "Test User"

    def test_can_bind_own_username_but_cannot_change_or_clear_binding(self):
        response = self.save({"student_number": self.student.username})
        assert response.status_code == 200
        self.version = response.json()["data"]["row_version"]
        response = self.save({"student_number": "2026999"})
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "STUDENT_NUMBER_LOCKED"
        assert self.save({"student_number": ""}).status_code == 400
        assert self.save({"student_number": None}).status_code == 400
        response = self.save({"display_name": "新姓名"})
        assert response.status_code == 200
        assert response.json()["data"]["student_number"] == self.student.username

    def test_csrf_and_stale_version_rejected(self):
        assert self.save({"student_number": "2026001"}, csrf=False).status_code == 403
        assert self.save({"student_number": "2026001"}, version=self.version + 5).status_code == 412
        self.student.refresh_from_db()
        assert self.student.student_number is None

    def test_other_portal_cannot_bind_but_can_edit_name(self):
        grant_teacher(self.student)
        self.client.get("/api/v2/auth/csrf", **{**HEADERS, "HTTP_X_PORTAL": "TEACHING"})
        with (
            patch("apps.accounts.views.check_login_rate_limit"),
            patch("apps.accounts.views.clear_login_rate_limit"),
        ):
            login = self.client.post(
                "/api/v2/auth/login",
                {"identifier": self.student.username, "password": "ValidPassword!234"},
                content_type="application/json",
                HTTP_X_CSRFTOKEN=self.client.cookies["csrftoken"].value,
                **{**HEADERS, "HTTP_X_PORTAL": "TEACHING"},
            )
        assert login.status_code == 200
        self.version = login.json()["data"]["row_version"]
        assert self.save(
            {"student_number": "2026001"}, headers={**HEADERS, "HTTP_X_PORTAL": "TEACHING"}
        ).status_code == 403
        assert self.save({}, headers={**HEADERS, "HTTP_X_PORTAL": "TEACHING"}).status_code == 200

    def test_new_accounts_cannot_shadow_bound_student_number(self):
        assert self.save({"student_number": "2026001"}).status_code == 200
        with self.assertRaises(AccountAlreadyExists):
            create_user(
                email="new@example.edu", username="2026001", display_name="新生",
                password="ValidPassword!234",
                context=ActorContext(self.student.public_id, "PLATFORM", "a" * 32),
            )
        with self.assertRaises(AccountAlreadyExists):
            start_registration(
                email="new@example.edu", username="2026001", display_name="新生",
                password="ValidPassword!234", role="STUDENT",
            )

    def test_teacher_imports_only_number_and_reuses_bound_account(self):
        assert self.save({"student_number": "002026001"}).status_code == 200
        teacher = create_teacher()
        context = CourseContext(teacher.public_id, "TEACHING", "a" * 32)
        draft = create_draft_course(teacher)
        course = publish_course(
            course_id=draft.public_id, actor=teacher,
            expected_version=draft.row_version, context=context,
        )
        users_before = User.objects.count()
        for _ in range(2):
            job = precheck_import(
                course_id=course.public_id, actor=teacher,
                rows=StringIO("student_number\n002026001\n"), filename="roster.csv",
                context=context,
            )
            assert job.summary["existing"] == 1 and job.summary["create"] == 0
            assert execute_import(job_id=job.public_id, actor=teacher, context=context).summary == {
                "total": 1, "succeeded": 1, "created": 0, "failed": 0,
            }
        assert User.objects.count() == users_before
        assert Enrollment.objects.filter(course=course, student=self.student).count() == 1
