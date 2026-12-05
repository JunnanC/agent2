import os
import re
from datetime import timedelta
from hashlib import sha256
from io import StringIO
from unittest.mock import patch

from django.contrib.auth.hashers import make_password
from django.core import mail
from django.core.management import call_command
from django.http import HttpResponse
from django.test import Client, TestCase
from django.utils import timezone

from apps.accounts.models import (
    PendingRegistration,
    PlatformAdminAssignment,
    TeacherQualification,
    User,
)
from apps.accounts.services import (
    ActorContext,
    change_teacher_qualification,
    grant_teacher_qualification,
)
from apps.core.models import AuditLog
from apps.courses.content_services import execute_import, precheck_import
from apps.courses.models import Enrollment
from apps.courses.services import ActorContext as CourseContext
from apps.courses.services import publish_course
from apps.courses.tests.helpers import create_draft_course, create_teacher

from .helpers import create_user, grant_admin

PROXY_HEADERS = {"HTTP_X_PROXY_CONTEXT": "ingress-v1", "REMOTE_ADDR": "127.0.0.1"}


class RegistrationTests(TestCase):
    password = "ValidPassword!234"

    def _client(self, portal: str) -> Client:
        client = Client(enforce_csrf_checks=True)
        response = client.get("/api/v2/auth/csrf", HTTP_X_PORTAL=portal, **PROXY_HEADERS)
        self.assertEqual(response.status_code, 200)
        return client

    def _post(
        self, client: Client, portal: str, path: str, data: dict, **headers: str
    ) -> HttpResponse:
        return client.post(
            path,
            data,
            content_type="application/json",
            HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value,
            HTTP_X_PORTAL=portal,
            **PROXY_HEADERS,
            **headers,
        )

    def _register(self, client: Client, portal: str, email: str) -> str:
        with patch("apps.accounts.views.check_registration_rate_limit"):
            response = self._post(
                client,
                portal,
                "/api/v2/auth/register",
                {
                    "email": email,
                    "username": email.split("@")[0],
                    "display_name": "Applicant",
                    "password": self.password,
                    **({"student_number": " 00AB_12 "} if portal == "USER" else {}),
                },
            )
        self.assertEqual(response.status_code, 202)
        self.assertFalse(User.objects.filter(email=email).exists())
        if portal == "USER":
            self.assertEqual(PendingRegistration.objects.get(email=email).student_number, "00ab_12")
        match = re.search(r"验证码是：([0-9]{6})", mail.outbox[-1].body)
        assert match is not None
        self.assertNotIn("token=", mail.outbox[-1].body)
        return match.group(1)

    def _login(self, client: Client, portal: str, email: str) -> int:
        with (
            patch("apps.accounts.views.check_login_rate_limit", return_value="test-key"),
            patch("apps.accounts.views.clear_login_rate_limit"),
        ):
            response = self._post(
                client,
                portal,
                "/api/v2/auth/login",
                {"identifier": email, "password": self.password},
            )
        return response.status_code

    def test_student_requires_email_verification_then_can_log_in(self) -> None:
        email = "student-new@example.edu"
        client = self._client("USER")
        token = self._register(client, "USER", email)
        self.assertEqual(self._login(client, "USER", email), 401)
        verified = self._post(
            client, "USER", "/api/v2/auth/verify-email", {"email": email, "code": token}
        )
        self.assertEqual(verified.status_code, 200)
        student = User.objects.get(email=email)
        self.assertEqual(student.registration_role, "STUDENT")
        self.assertEqual(student.student_number, "00ab_12")
        self.assertEqual(student.email, email)
        self.assertFalse(PendingRegistration.objects.filter(email=email).exists())
        self.assertEqual(self._login(client, "USER", email), 200)
        replay = self._post(
            client, "USER", "/api/v2/auth/verify-email", {"email": email, "code": token}
        )
        self.assertEqual(replay.status_code, 400)

        teacher = create_teacher()
        context = CourseContext(teacher.public_id, "TEACHING", "a" * 32)
        draft = create_draft_course(teacher)
        course = publish_course(
            course_id=draft.public_id,
            actor=teacher,
            expected_version=draft.row_version,
            context=context,
        )
        user_count = User.objects.count()
        for _ in range(2):
            job = precheck_import(
                course_id=course.public_id,
                actor=teacher,
                rows=StringIO("student_number\n00ab_12\n"),
                filename="students.csv",
                context=context,
            )
            self.assertEqual(job.summary["existing"], 1)
            result = execute_import(job_id=job.public_id, actor=teacher, context=context)
            self.assertEqual(result.summary["succeeded"], 1)
            self.assertEqual(result.summary["created"], 0)
        self.assertEqual(Enrollment.objects.filter(course=course, student=student).count(), 1)
        self.assertEqual(User.objects.count(), user_count)

    def test_teacher_cannot_enter_any_portal_until_approved(self) -> None:
        email = "teacher-new@example.edu"
        teacher_client = self._client("TEACHING")
        token = self._register(teacher_client, "TEACHING", email)
        wrong_portal = self._post(
            self._client("USER"),
            "USER",
            "/api/v2/auth/verify-email",
            {"email": email, "code": token},
        )
        self.assertEqual(wrong_portal.status_code, 400)
        verified = self._post(
            teacher_client, "TEACHING", "/api/v2/auth/verify-email", {"email": email, "code": token}
        )
        self.assertEqual(verified.status_code, 200)
        user = User.objects.get(email=email)
        qualification = TeacherQualification.objects.get(user=user)
        self.assertEqual(qualification.status, "PENDING")
        self.assertIsNone(qualification.granted_at)
        self.assertEqual(self._login(self._client("USER"), "USER", email), 403)
        self.assertEqual(self._login(teacher_client, "TEACHING", email), 403)

        admin = create_user(email="admin@example.edu", username="admin")
        grant_admin(admin)
        grant_teacher_qualification(
            user_public_id=user.public_id,
            reason="Approved application",
            expected_user_version=user.row_version,
            actor=admin,
            context=ActorContext(admin.public_id, "PLATFORM", "a" * 32),
        )
        self.assertEqual(self._login(teacher_client, "TEACHING", email), 200)
        self.assertEqual(self._login(self._client("USER"), "USER", email), 403)

    def test_expired_link_and_existing_email(self) -> None:
        email = "expired@example.edu"
        client = self._client("USER")
        token = self._register(client, "USER", email)
        PendingRegistration.objects.filter(email=email).update(expires_at=timezone.now())
        self.assertEqual(
            self._post(
                client, "USER", "/api/v2/auth/verify-email", {"email": email, "code": token}
            ).status_code,
            400,
        )
        existing = create_user(email="existing@example.edu", username="existing")
        count = len(mail.outbox)
        with patch("apps.accounts.views.check_registration_rate_limit"):
            response = self._post(
                client,
                "USER",
                "/api/v2/auth/register",
                {
                    "email": existing.email,
                    "username": "another",
                    "student_number": "2026002",
                    "display_name": "Other",
                    "password": self.password,
                },
            )
        self.assertEqual(response.status_code, 202)
        self.assertEqual(len(mail.outbox), count)

    def test_rejected_teacher_stays_out_of_both_portals(self) -> None:
        email = "rejected@example.edu"
        client = self._client("TEACHING")
        token = self._register(client, "TEACHING", email)
        self._post(client, "TEACHING", "/api/v2/auth/verify-email", {"email": email, "code": token})
        qualification = TeacherQualification.objects.get(user__email=email)
        admin = create_user(email="admin@example.edu", username="admin")
        grant_admin(admin)
        change_teacher_qualification(
            qualification_public_id=qualification.public_id,
            status=TeacherQualification.Status.REJECTED,
            reason="Application rejected",
            expected_version=qualification.row_version,
            actor=admin,
            context=ActorContext(admin.public_id, "PLATFORM", "b" * 32),
        )
        self.assertEqual(self._login(self._client("USER"), "USER", email), 403)
        self.assertEqual(self._login(client, "TEACHING", email), 403)

    def test_admin_reviews_registered_teacher_via_api_then_teacher_can_log_in(self) -> None:
        for approve in (True, False):
            with self.subTest(approve=approve):
                email = f"review-{approve}@example.edu".lower()
                teacher_client = self._client("TEACHING")
                code = self._register(teacher_client, "TEACHING", email)
                self.assertEqual(
                    self._post(
                        teacher_client,
                        "TEACHING",
                        "/api/v2/auth/verify-email",
                        {"email": email, "code": code},
                    ).status_code,
                    200,
                )
                self.assertEqual(self._login(teacher_client, "TEACHING", email), 403)
                admin = create_user(
                    email=f"admin-{approve}@example.edu".lower(),
                    username=f"admin-{approve}".lower(),
                )
                grant_admin(admin)
                admin_client = self._client("PLATFORM")
                self.assertEqual(self._login(admin_client, "PLATFORM", admin.email), 200)
                listing = admin_client.get(
                    "/api/v2/platform/teacher-qualifications?status=PENDING",
                    HTTP_X_PORTAL="PLATFORM",
                    **PROXY_HEADERS,
                )
                self.assertEqual(listing.status_code, 200)
                user = User.objects.get(email=email)
                application = next(
                    row for row in listing.json()["data"] if row["user_id"] == user.public_id
                )
                self.assertEqual(application["status"], "PENDING")
                if approve:
                    response = self._post(
                        admin_client,
                        "PLATFORM",
                        f"/api/v2/platform/users/{user.public_id}/teacher-qualification",
                        {"reason": "已核实教师资料"},
                        HTTP_IF_MATCH=f'"{application["user_row_version"]}"',
                        HTTP_IDEMPOTENCY_KEY="approve-teacher-test",
                    )
                    self.assertEqual(response.status_code, 201)
                else:
                    response = admin_client.patch(
                        f"/api/v2/platform/teacher-qualifications/{application['public_id']}",
                        {"status": "REJECTED", "reason": "资料未通过核验"},
                        content_type="application/json",
                        HTTP_X_PORTAL="PLATFORM",
                        HTTP_X_CSRFTOKEN=admin_client.cookies["csrftoken"].value,
                        HTTP_IF_MATCH=f'"{application["row_version"]}"',
                        **PROXY_HEADERS,
                    )
                    self.assertEqual(response.status_code, 200)
                self.assertEqual(
                    response.json()["data"]["status"], "ACTIVE" if approve else "REJECTED"
                )
                self.assertEqual(
                    self._login(teacher_client, "TEACHING", email), 200 if approve else 403
                )

    def test_mail_failure_does_not_keep_pending_registration(self) -> None:
        client = self._client("USER")
        with (
            patch("apps.accounts.views.check_registration_rate_limit"),
            patch("apps.accounts.registration.send_mail", side_effect=OSError("smtp down")),
        ):
            response = self._post(
                client,
                "USER",
                "/api/v2/auth/register",
                {
                    "email": "mail-failure@example.edu",
                    "username": "mail-failure",
                    "student_number": "2026003",
                    "display_name": "Mail Failure",
                    "password": self.password,
                },
            )
        self.assertEqual(response.status_code, 503)
        self.assertFalse(
            PendingRegistration.objects.filter(email="mail-failure@example.edu").exists()
        )

    def test_student_number_required_and_format_checked_before_email_sent(self) -> None:
        client = self._client("USER")
        values = {
            "email": "new@example.edu",
            "username": "new-student",
            "display_name": "学生",
            "password": self.password,
        }
        for number in (None, "", "12", "a" * 33, "2026 001", "学号123", "abc@edu"):
            with (
                self.subTest(number=number),
                patch("apps.accounts.views.check_registration_rate_limit"),
            ):
                data = {**values, **({"student_number": number} if number is not None else {})}
                response = self._post(client, "USER", "/api/v2/auth/register", data)
                self.assertEqual(response.status_code, 400)
                self.assertFalse(PendingRegistration.objects.filter(email=values["email"]).exists())
        self.assertEqual(len(mail.outbox), 0)

    def test_registration_rejects_used_number_and_username(self) -> None:
        existing = create_user(username="2026002")
        User.objects.filter(pk=existing.pk).update(student_number="2026001")
        client = self._client("USER")
        for number in ("2026001", "2026002"):
            with (
                self.subTest(number=number),
                patch("apps.accounts.views.check_registration_rate_limit"),
            ):
                response = self._post(
                    client,
                    "USER",
                    "/api/v2/auth/register",
                    {
                        "email": "new@example.edu",
                        "username": "new-student",
                        "display_name": "学生",
                        "password": self.password,
                        "student_number": number,
                    },
                )
                self.assertEqual(response.status_code, 409)
                self.assertEqual(response.json()["error"]["code"], "STUDENT_NUMBER_ALREADY_USED")
                self.assertFalse(
                    PendingRegistration.objects.filter(email="new@example.edu").exists()
                )

    def test_verification_rechecks_number_claimed_after_registration(self) -> None:
        client = self._client("USER")
        email = "late@example.edu"
        token = self._register(client, "USER", email)
        other = create_user(username="different-student")
        User.objects.filter(pk=other.pk).update(student_number="00ab_12")
        response = self._post(
            client, "USER", "/api/v2/auth/verify-email", {"email": email, "code": token}
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["error"]["code"], "STUDENT_NUMBER_ALREADY_USED")
        self.assertFalse(User.objects.filter(email=email).exists())
        self.assertTrue(PendingRegistration.objects.filter(email=email).exists())

    def test_only_first_verified_pending_registration_can_claim_number(self) -> None:
        client = self._client("USER")
        first = self._register(client, "USER", "first@example.edu")
        second = self._register(client, "USER", "second@example.edu")
        self.assertEqual(
            self._post(
                client,
                "USER",
                "/api/v2/auth/verify-email",
                {"email": "first@example.edu", "code": first},
            ).status_code,
            200,
        )
        self.assertEqual(
            self._post(
                client,
                "USER",
                "/api/v2/auth/verify-email",
                {"email": "second@example.edu", "code": second},
            ).status_code,
            409,
        )
        self.assertEqual(User.objects.filter(student_number="00ab_12").count(), 1)
        self.assertFalse(User.objects.filter(email="second@example.edu").exists())

    def test_teacher_registration_rejects_student_number(self) -> None:
        client = self._client("TEACHING")
        response = self._post(
            client,
            "TEACHING",
            "/api/v2/auth/register",
            {
                "email": "teacher@example.edu",
                "username": "new-teacher",
                "display_name": "教师",
                "password": self.password,
                "student_number": "2026001",
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(PendingRegistration.objects.exists())

    def test_legacy_pending_link_is_rejected(self) -> None:
        client = self._client("USER")
        token = "legacy-registration-token"
        PendingRegistration.objects.create(
            email="legacy@example.edu",
            username="legacy-student",
            display_name="旧注册",
            password_hash=make_password(self.password),
            role="STUDENT",
            token_hash=sha256(token.encode()).hexdigest(),
            expires_at=timezone.now() + timedelta(hours=1),
        )
        response = self._post(client, "USER", "/api/v2/auth/verify-email", {"token": token})
        self.assertEqual(response.status_code, 400)
        self.assertFalse(User.objects.filter(email="legacy@example.edu").exists())

    def test_only_server_command_can_grant_platform_admin(self) -> None:
        admin = create_user(email="admin@example.edu", username="admin")
        grant_admin(admin)
        target = create_user(email="target@example.edu", username="target")
        client = self._client("PLATFORM")
        self.assertEqual(self._login(client, "PLATFORM", admin.email), 200)
        response = self._post(
            client,
            "PLATFORM",
            f"/api/v2/platform/users/{target.public_id}/admin-assignment",
            {"reason": "Unauthorized"},
            HTTP_IDEMPOTENCY_KEY="blocked-admin-grant",
        )
        self.assertEqual(response.status_code, 404)
        call_command("add_platform_admin", email=target.email, reason="Approved operator request")
        self.assertTrue(
            PlatformAdminAssignment.objects.filter(user=target, status="ACTIVE").exists()
        )
        self.assertTrue(AuditLog.objects.filter(action="platform.admin.assignment.change").exists())

        with patch.dict(os.environ, {"PLATFORM_ADMIN_BOOTSTRAP_PASSWORD": self.password}):
            call_command(
                "add_platform_admin",
                email="new-admin@example.edu",
                username="new-admin",
                display_name="New Admin",
                reason="Approved operator request",
            )
        self.assertTrue(User.objects.filter(email="new-admin@example.edu").exists())
