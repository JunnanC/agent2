from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from django.contrib.auth.hashers import is_password_usable
from django.test import Client, TestCase
from django.utils import timezone
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.accounts.models import User
from apps.accounts.services import authenticate_credentials
from apps.accounts.tests.helpers import create_user, grant_admin
from apps.courses.content_services import (
    create_import_job,
    execute_import,
    precheck_import,
)
from apps.courses.content_views import PlatformImportDetailView, TeachingImportDetailView
from apps.courses.models import Enrollment
from apps.courses.services import ActorContext, publish_course
from apps.courses.tasks import run_enrollment_import, run_enrollment_import_precheck
from apps.courses.tests.helpers import create_draft_course, create_teacher


class RosterActivationTests(TestCase):
    def setUp(self):
        self.teacher = create_teacher()
        self.admin = create_user(username="roster-admin", email="roster-admin@example.edu")
        grant_admin(self.admin)
        self.context = ActorContext(self.admin.public_id, "PLATFORM", "a" * 32)
        draft = create_draft_course(self.teacher)
        self.course = publish_course(
            course_id=draft.public_id,
            actor=self.teacher,
            expected_version=draft.row_version,
            context=ActorContext(self.teacher.public_id, "TEACHING", "a" * 32),
        )

    def precheck(self, rows):
        return precheck_import(
            course_id=self.course.public_id,
            actor=self.admin,
            rows=StringIO("student_number,display_name\n" + rows),
            filename="roster.xlsx",
            context=self.context,
        )

    def execute(self, job):
        return execute_import(job_id=job.public_id, actor=self.admin, context=self.context)

    def get_result(self, job, actor):
        request = APIRequestFactory().get("/")
        request.portal = "PLATFORM" if actor == self.admin else "TEACHING"
        force_authenticate(request, user=actor)
        view = PlatformImportDetailView if actor == self.admin else TeachingImportDetailView
        return view.as_view()(request, course_id=self.course.public_id, job_id=job.public_id)

    def test_create_reuse_activate_and_hide_used_code(self):
        existing = create_user(username="old-student")
        User.objects.filter(pk=existing.pk).update(
            student_number="20240002", display_name="已有学生"
        )
        rows = "20240001,新生\n20240002,已有学生\n20240003,重复\n20240003,其他姓名\n"
        job = self.precheck(rows)
        assert job.summary == {"total": 4, "valid": 2, "create": 1, "existing": 1, "errors": 2}
        assert not User.objects.filter(student_number="20240001").exists()
        assert self.execute(job).summary["created"] == 1
        student = User.objects.get(student_number="20240001")
        assert not is_password_usable(student.password)
        assert Enrollment.objects.filter(course=self.course, status="ACTIVE").count() == 2
        existing.refresh_from_db()
        assert is_password_usable(existing.password)

        original = self.get_result(job, self.admin)
        assert original.status_code == 200 and original["Cache-Control"] == "private, no-store"
        code = original.data["data"]["items"][0]["activation_code"]
        assert code
        assert self.get_result(job, create_teacher(suffix="outsider")).status_code == 403
        job2 = self.precheck(rows)
        assert job2.summary["create"] == 0
        assert self.execute(job2).summary["created"] == 0
        assert Enrollment.objects.filter(course=self.course, status="ACTIVE").count() == 2

        headers = {
            "HTTP_X_PORTAL": "USER",
            "HTTP_X_PROXY_CONTEXT": "ingress-v1",
            "REMOTE_ADDR": "127.0.0.1",
        }
        client = Client(enforce_csrf_checks=True)
        assert client.get("/api/v2/auth/csrf", **headers).status_code == 200
        path = "/api/v2/auth/activate-student"
        payload = {
            "student_number": student.student_number,
            "code": code,
            "password": "MyPrivatePassword!72",
        }
        assert (
            client.post(path, payload, content_type="application/json", **headers).status_code
            == 403
        )
        headers["HTTP_X_CSRFTOKEN"] = client.cookies["csrftoken"].value
        with (
            patch("apps.accounts.views.check_login_rate_limit"),
            patch("apps.accounts.views.clear_login_rate_limit"),
        ):
            assert (
                client.post(
                    path,
                    {**payload, "student_number": "20240002"},
                    content_type="application/json",
                    **headers,
                ).status_code
                == 400
            )
            assert (
                client.post(path, payload, content_type="application/json", **headers).status_code
                == 200
            )
            assert (
                client.post(path, payload, content_type="application/json", **headers).status_code
                == 400
            )
        assert authenticate_credentials(student.student_number, payload["password"]) == student
        assert self.get_result(job, self.admin).data["data"]["items"][0]["activation_code"] is None

    def test_expired_code_hidden_and_failed_enrollment_rolls_back_account(self):
        job = self.precheck("20240001,新生\n")
        self.execute(job)
        original = self.get_result(job, self.admin).data["data"]["items"][0]["activation_code"]
        job.items.update(activation_expires_at=timezone.now() - timedelta(seconds=1))
        expired = self.get_result(job, self.admin).data["data"]["items"][0]
        assert expired["activation_code"] is None and expired["activation_can_renew"]
        request = APIRequestFactory().patch("/", {"row_no": 2}, format="json")
        request.portal = "PLATFORM"
        force_authenticate(request, user=self.admin)
        renewed = PlatformImportDetailView.as_view()(
            request, course_id=self.course.public_id, job_id=job.public_id
        )
        assert (
            renewed.status_code == 200
            and renewed.data["data"]["items"][0]["activation_code"] != original
        )
        type(self.course).objects.filter(pk=self.course.pk).update(capacity=1)
        failed = self.execute(self.precheck("20240002,无法加入\n"))
        assert failed.summary["failed"] == 1
        assert not User.objects.filter(student_number="20240002").exists()


class TeacherRosterPermissionsTests(TestCase):
    def setUp(self):
        self.teacher = create_teacher()
        self.context = ActorContext(self.teacher.public_id, "TEACHING", "a" * 32)
        draft = create_draft_course(self.teacher)
        self.course = publish_course(
            course_id=draft.public_id,
            actor=self.teacher,
            expected_version=draft.row_version,
            context=self.context,
        )

    def precheck(self, rows):
        return precheck_import(
            course_id=self.course.public_id,
            actor=self.teacher,
            rows=StringIO("student_number,display_name\n" + rows),
            filename="roster.csv",
            context=self.context,
        )

    def test_teacher_only_enrolls_existing_students(self):
        existing = create_user(username="20240002", display_name="已有学生")
        User.objects.filter(pk=existing.pk).update(student_number="20240002")
        before = User.objects.count()
        job = self.precheck("20240001,新生\n20240002,已有学生\n")
        assert job.summary == {"total": 2, "valid": 1, "create": 0, "existing": 1, "errors": 1}
        assert job.items.get(student_number="20240001").error_code == "USER_NOT_FOUND"
        result = execute_import(job_id=job.public_id, actor=self.teacher, context=self.context)
        assert result.summary == {"total": 2, "succeeded": 1, "created": 0, "failed": 1}
        assert User.objects.count() == before
        assert Enrollment.objects.filter(course=self.course, student=existing).exists()

    def test_worker_precheck_and_old_create_rows_cannot_create_accounts(self):
        job = create_import_job(
            course_id=self.course.public_id,
            actor=self.teacher,
            csv_payload="student_number,display_name\n20240001,新生\n",
            filename="roster.csv",
            context=self.context,
        )
        before = User.objects.count()
        run_enrollment_import_precheck.run(job.public_id, self.teacher.pk)
        job.refresh_from_db()
        assert job.summary["create"] == 0
        assert job.items.get().error_code == "USER_NOT_FOUND"
        # Simulate a previously prechecked task or an old client resubmitting it.
        job.items.update(status="CREATE", error_code="")
        run_enrollment_import.run(job.public_id, self.teacher.pk)
        job.refresh_from_db()
        assert job.summary["created"] == 0 and job.summary["failed"] == 1
        assert job.items.get().error_code == "USER_NOT_FOUND"
        assert User.objects.count() == before
        assert not Enrollment.objects.filter(course=self.course).exists()

    @patch("apps.accounts.services.enqueue_relay_after_commit")
    def test_failed_import_can_retry_after_administrator_creates_account(self, relay):
        from apps.accounts.services import ActorContext as AccountContext
        from apps.accounts.student_imports import import_students

        job = self.precheck("20240001,新生\n")
        execute_import(job_id=job.public_id, actor=self.teacher, context=self.context)
        admin = create_user(username="roster-admin", email="roster-admin@example.edu")
        grant_admin(admin)
        rows = import_students(
            csv_payload="学生学号,学生姓名\n20240001,新生\n",
            initial_password="Student-2026!abc",
            context=AccountContext(admin.public_id, "PLATFORM", "b" * 32),
        )
        assert rows[0]["status"] == "CREATED"
        result = execute_import(job_id=job.public_id, actor=self.teacher, context=self.context)
        assert result.summary["succeeded"] == 1 and result.summary["created"] == 0
        assert job.items.get().activation_nonce is None

    def test_teacher_cannot_read_or_renew_legacy_activation_codes(self):
        from apps.accounts.errors import PortalAccessDenied
        from apps.accounts.services import ActorContext as AccountContext
        from apps.courses.student_activation import renew_activation

        admin = create_user(username="roster-admin", email="roster-admin@example.edu")
        grant_admin(admin)
        context = AccountContext(admin.public_id, "PLATFORM", "b" * 32)
        job = precheck_import(
            course_id=self.course.public_id,
            actor=admin,
            rows=StringIO("student_number,display_name\n20240001,新生\n"),
            filename="roster.csv",
            context=context,
        )
        execute_import(job_id=job.public_id, actor=admin, context=context)
        # A teacher used to be able to create this same job and own its activation codes.
        type(job).objects.filter(pk=job.pk).update(created_by=self.teacher)
        job.items.update(activation_expires_at=timezone.now() - timedelta(seconds=1))
        factory = APIRequestFactory()
        for method in ("get", "patch"):
            req = getattr(factory, method)("/", {"row_no": 2}, format="json")
            req.portal = "TEACHING"
            force_authenticate(req, user=self.teacher)
            result = TeachingImportDetailView.as_view()(
                req,
                course_id=self.course.public_id,
                job_id=job.public_id,
            )
            if method == "patch":
                assert result.status_code == 403
            else:
                assert result.status_code == 200
                item = result.data["data"]["items"][0]
                assert not any(key.startswith("activation_") for key in item)
        with self.assertRaises(PortalAccessDenied):
            renew_activation(
                job_id=job.public_id, course_id=self.course.public_id, actor=self.teacher, row_no=2
            )

    def test_creation_requires_active_admin_assignment_and_platform_portal(self):
        from apps.courses.errors import CourseGrantRequired

        with self.assertRaises(CourseGrantRequired):
            precheck_import(
                course_id=self.course.public_id,
                actor=self.teacher,
                rows=StringIO("student_number,display_name\n20240001,新生\n"),
                filename="roster.csv",
                context=ActorContext(self.teacher.public_id, "PLATFORM", "b" * 32),
            )
        grant_admin(self.teacher)
        job = self.precheck("20240001,新生\n")
        assert job.summary["create"] == 0
        execute_import(job_id=job.public_id, actor=self.teacher, context=self.context)
        assert not User.objects.filter(student_number="20240001").exists()
