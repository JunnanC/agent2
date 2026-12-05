from datetime import timedelta
from unittest.mock import patch

from django.core import mail
from django.test import Client, TestCase
from django.utils import timezone

from apps.accounts.models import PendingRegistration, User

from . import test_registration
from .helpers import create_user


class EmailCodeTests(TestCase):
    password = test_registration.RegistrationTests.password
    _client = test_registration.RegistrationTests._client
    _post = test_registration.RegistrationTests._post
    _register = test_registration.RegistrationTests._register

    def verify(self, client, email, code, portal="USER"):
        return self._post(client, portal, "/api/v2/auth/verify-email", {
            "email": email, "code": code,
        })

    def resend(self, client, email, portal="USER"):
        with patch("apps.accounts.views.check_registration_rate_limit"):
            return self._post(client, portal, "/api/v2/auth/resend-email-code", {"email": email})

    def allow_resend(self, email):
        PendingRegistration.objects.filter(email=email).update(
            last_sent_at=timezone.now() - timedelta(seconds=61)
        )

    def test_leading_zero_normalization_and_no_plaintext_code(self):
        client = self._client("USER")
        with patch("apps.accounts.registration.secrets.randbelow", return_value=7):
            code = self._register(client, "USER", "code@example.edu")
        self.assertEqual(code, "000007")
        pending = PendingRegistration.objects.get()
        self.assertNotEqual(pending.token_hash, code)
        self.assertAlmostEqual((pending.expires_at - pending.last_sent_at).total_seconds(), 300)
        self.assertEqual(self.verify(client, " CODE@EXAMPLE.EDU ", code).status_code, 200)

    def test_five_errors_persist_and_correct_code_is_then_rejected(self):
        client = self._client("USER")
        code = self._register(client, "USER", "attempts@example.edu")
        wrong = "000000" if code != "000000" else "111111"
        for attempt in range(1, 6):
            response = self.verify(client, "attempts@example.edu", wrong)
            self.assertEqual(response.status_code, 400)
            self.assertEqual(PendingRegistration.objects.get().failed_attempts, attempt)
        self.assertEqual(response.json()["error"]["code"], "VERIFICATION_ATTEMPTS_EXCEEDED")
        self.assertEqual(self.verify(client, "attempts@example.edu", code).status_code, 400)
        self.assertFalse(User.objects.filter(email="attempts@example.edu").exists())

    def test_resend_cooldown_replaces_code_and_resets_attempts(self):
        client = self._client("USER")
        with patch("apps.accounts.registration.secrets.randbelow", return_value=1):
            old = self._register(client, "USER", "resend@example.edu")
        blocked = self.resend(client, "resend@example.edu")
        self.assertEqual(blocked.status_code, 429)
        self.assertGreater(blocked.json()["error"]["detail"]["retry_after"], 0)
        self.assertEqual(len(mail.outbox), 1)
        self.allow_resend("resend@example.edu")
        PendingRegistration.objects.update(failed_attempts=5)
        with patch("apps.accounts.registration.secrets.randbelow", side_effect=[1, 2]):
            self.assertEqual(self.resend(client, "resend@example.edu").status_code, 202)
        self.assertEqual(PendingRegistration.objects.get().failed_attempts, 0)
        self.assertEqual(self.verify(client, "resend@example.edu", old).status_code, 400)
        self.assertEqual(self.verify(client, "resend@example.edu", "000002").status_code, 200)

    def test_mail_failure_preserves_old_code(self):
        client = self._client("USER")
        code = self._register(client, "USER", "failure@example.edu")
        self.allow_resend("failure@example.edu")
        before = PendingRegistration.objects.values().get()
        with patch("apps.accounts.registration.send_mail", side_effect=OSError("smtp down")):
            self.assertEqual(self.resend(client, "failure@example.edu").status_code, 503)
        self.assertEqual(PendingRegistration.objects.values().get(), before)
        self.assertEqual(self.verify(client, "failure@example.edu", code).status_code, 200)

    def test_mail_backend_returning_zero_does_not_leave_an_unsent_challenge(self):
        client = self._client("USER")
        with (
            patch("apps.accounts.views.check_registration_rate_limit"),
            patch("apps.accounts.registration.send_mail", return_value=0),
        ):
            response = self._post(client, "USER", "/api/v2/auth/register", {
                "email": "unsent@example.edu", "username": "unsent", "display_name": "Unsent",
                "password": self.password, "student_number": "unsent123",
            })
        self.assertEqual(response.status_code, 503)
        self.assertFalse(PendingRegistration.objects.filter(email="unsent@example.edu").exists())

    def test_same_digits_for_two_emails_do_not_collide_or_cross_verify(self):
        client = self._client("TEACHING")
        with patch("apps.accounts.registration.secrets.randbelow", return_value=42):
            first = self._register(client, "TEACHING", "first@example.edu")
            self._register(client, "TEACHING", "second@example.edu")
        self.assertEqual(PendingRegistration.objects.values("token_hash").distinct().count(), 2)
        for email, expected in (("missing@example.edu", 400), ("first@example.edu", 200),
                                ("second@example.edu", 200)):
            self.assertEqual(self.verify(client, email, first, "TEACHING").status_code, expected)

    def test_resend_unknown_existing_and_wrong_portal_are_generic(self):
        client = self._client("USER")
        create_user(email="existing@example.edu", username="existing")
        teacher = self._client("TEACHING")
        self._register(teacher, "TEACHING", "teacher@example.edu")
        count = len(mail.outbox)
        for email in ("unknown@example.edu", "existing@example.edu", "teacher@example.edu"):
            self.assertEqual(self.resend(client, email).status_code, 202)
        self.assertEqual(len(mail.outbox), count)

    def test_resend_requires_csrf_and_valid_portal(self):
        response = Client(enforce_csrf_checks=True).post(
            "/api/v2/auth/resend-email-code", {"email": "new@example.edu"},
            content_type="application/json", HTTP_X_PORTAL="USER",
            **test_registration.PROXY_HEADERS,
        )
        self.assertEqual(response.status_code, 403)
        client = self._client("PLATFORM")
        self.assertEqual(self.resend(client, "new@example.edu", "PLATFORM").status_code, 403)

    def test_resend_uses_shared_limiter_and_fails_closed_when_redis_unavailable(self):
        client = self._client("USER")
        self._register(client, "USER", "redis@example.edu")
        with patch("apps.accounts.security._redis_client", side_effect=OSError("redis down")):
            response = self._post(client, "USER", "/api/v2/auth/resend-email-code", {
                "email": "redis@example.edu",
            })
        self.assertEqual(response.status_code, 503)
        self.assertEqual(len(mail.outbox), 1)

    def test_code_format_rejects_non_ascii_digits_and_token_only(self):
        client = self._client("USER")
        for code in ("12345", "1234567", "１２３４５６", "12a456", "123456\n", " 123456"):
            self.assertEqual(self.verify(client, "format@example.edu", code).status_code, 400)
        response = self._post(client, "USER", "/api/v2/auth/verify-email", {"token": "old-token"})
        self.assertEqual(response.status_code, 400)

    def test_repeated_registration_cannot_replace_details_during_cooldown(self):
        client = self._client("USER")
        self._register(client, "USER", "cooldown@example.edu")
        before = PendingRegistration.objects.values().get()
        with patch("apps.accounts.views.check_registration_rate_limit"):
            response = self._post(client, "USER", "/api/v2/auth/register", {
                "email": "cooldown@example.edu", "username": "changed", "display_name": "Changed",
                "password": "ChangedPassword!234", "student_number": "changed123",
            })
        self.assertEqual(response.status_code, 429)
        self.assertEqual(PendingRegistration.objects.values().get(), before)
        self.assertEqual(len(mail.outbox), 1)

    def test_fresh_registration_can_change_portal_after_cooldown(self):
        student = self._client("USER")
        teacher = self._client("TEACHING")
        email = "switch@example.edu"
        with patch("apps.accounts.registration.secrets.randbelow", return_value=1):
            old = self._register(student, "USER", email)
        values = {
            "email": email, "username": "switch", "display_name": "Teacher",
            "password": self.password,
        }
        with patch("apps.accounts.views.check_registration_rate_limit"):
            blocked = self._post(teacher, "TEACHING", "/api/v2/auth/register", values)
        self.assertEqual(blocked.status_code, 429)
        self.assertEqual(PendingRegistration.objects.get().role, "STUDENT")
        self.allow_resend(email)
        with (
            patch("apps.accounts.views.check_registration_rate_limit"),
            patch("apps.accounts.registration.secrets.randbelow", return_value=2),
        ):
            self.assertEqual(
                self._post(teacher, "TEACHING", "/api/v2/auth/register", values).status_code, 202
            )
        self.assertEqual(PendingRegistration.objects.get().role, "TEACHER")
        self.assertIsNone(PendingRegistration.objects.get().student_number)
        self.assertEqual(self.verify(student, email, old).status_code, 400)
        self.assertEqual(self.verify(teacher, email, "000002", "TEACHING").status_code, 200)
