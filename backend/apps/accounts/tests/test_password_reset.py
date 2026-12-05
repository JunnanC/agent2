import re
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.hashers import check_password
from django.core import mail
from django.test import Client, TestCase
from django.utils import timezone

from apps.accounts.models import PasswordResetChallenge, User

from . import test_registration
from .helpers import create_user

PROXY_HEADERS = test_registration.PROXY_HEADERS


class PasswordResetTests(TestCase):
    password = test_registration.RegistrationTests.password
    new_password = "NewPassword!234567"
    _client = test_registration.RegistrationTests._client
    _post = test_registration.RegistrationTests._post
    _login = test_registration.RegistrationTests._login

    def setUp(self):
        self.user = create_user()
        self.client = self._client("USER")

    def send(self, email="user@example.edu", *, portal="USER", resend=False):
        action = "resend" if resend else "request"
        with patch("apps.accounts.views.check_registration_rate_limit"):
            return self._post(
                self.client, portal, f"/api/v2/auth/password-reset/{action}", {"email": email}
            )

    def code(self):
        match = re.search(r"验证码是：([0-9]{6})", mail.outbox[-1].body)
        assert match is not None
        return match.group(1)

    def confirm(self, code, *, email="user@example.edu", password=None):
        return self._post(
            self.client,
            "USER",
            "/api/v2/auth/password-reset/confirm",
            {
                "email": email,
                "code": code,
                "new_password": password or self.new_password,
            },
        )

    def test_reset_changes_password_revokes_session_and_consumes_code(self):
        old_session = self._client("USER")
        self.assertEqual(self._login(old_session, "USER", self.user.email), 200)
        with patch("apps.accounts.password_reset.secrets.randbelow", return_value=7):
            self.assertEqual(self.send().status_code, 202)
        self.assertEqual(self.code(), "000007")
        challenge = PasswordResetChallenge.objects.get()
        self.assertNotEqual(challenge.token_hash, self.code())
        self.assertEqual(self.confirm(self.code()).status_code, 200)
        self.user.refresh_from_db()
        self.assertTrue(check_password(self.new_password, self.user.password))
        self.assertFalse(check_password(self.password, self.user.password))
        self.assertEqual(self.user.security_version, 2)
        self.assertFalse(PasswordResetChallenge.objects.exists())
        self.assertEqual(self.confirm(self.code()).status_code, 400)
        response = old_session.get("/api/v2/me", HTTP_X_PORTAL="USER", **PROXY_HEADERS)
        self.assertEqual(response.status_code, 401)

    def test_wrong_attempts_commit_and_fifth_error_locks_code(self):
        self.send()
        correct = self.code()
        wrong = "000000" if correct != "000000" else "111111"
        for attempt in range(1, 6):
            response = self.confirm(wrong)
            self.assertEqual(response.status_code, 400)
            self.assertEqual(PasswordResetChallenge.objects.get().failed_attempts, attempt)
        self.assertEqual(response.json()["error"]["code"], "PASSWORD_RESET_ATTEMPTS_EXCEEDED")
        self.assertEqual(self.confirm(correct).status_code, 400)
        self.user.refresh_from_db()
        self.assertTrue(check_password(self.password, self.user.password))

    def test_expired_code_and_wrong_email_do_not_change_password(self):
        self.send()
        self.assertEqual(self.confirm(self.code(), email="other@example.edu").status_code, 400)
        PasswordResetChallenge.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.confirm(self.code()).status_code, 400)
        self.user.refresh_from_db()
        self.assertTrue(check_password(self.password, self.user.password))

    def test_resend_cooldown_replaces_code_and_resets_attempts(self):
        with patch("apps.accounts.password_reset.secrets.randbelow", return_value=1):
            self.send()
        self.assertEqual(self.send(resend=True).status_code, 429)
        PasswordResetChallenge.objects.update(
            last_sent_at=timezone.now() - timedelta(seconds=61),
            failed_attempts=5,
        )
        with patch("apps.accounts.password_reset.secrets.randbelow", side_effect=[1, 2]):
            self.assertEqual(self.send(resend=True).status_code, 202)
        self.assertEqual(PasswordResetChallenge.objects.get().failed_attempts, 0)
        self.assertEqual(self.confirm("000001").status_code, 400)
        self.assertEqual(self.confirm("000002").status_code, 200)

    def test_mail_failure_preserves_old_challenge(self):
        self.send()
        code = self.code()
        PasswordResetChallenge.objects.update(
            last_sent_at=timezone.now() - timedelta(seconds=61),
        )
        before = PasswordResetChallenge.objects.values().get()
        with patch("apps.accounts.password_reset.send_mail", side_effect=OSError("smtp down")):
            self.assertEqual(self.send(resend=True).status_code, 503)
        self.assertEqual(PasswordResetChallenge.objects.values().get(), before)
        self.assertEqual(self.confirm(code).status_code, 200)

    def test_unsent_code_does_not_leave_a_challenge(self):
        with patch("apps.accounts.password_reset.send_mail", return_value=0):
            self.assertEqual(self.send().status_code, 503)
        self.assertFalse(PasswordResetChallenge.objects.exists())

    def test_unknown_email_has_same_success_response_in_all_portals(self):
        for portal in ("USER", "TEACHING", "PLATFORM"):
            with self.subTest(portal=portal):
                known = self.send(portal=portal)
                unknown = self.send("unknown@example.edu", portal=portal)
                self.assertEqual(known.status_code, 202)
                self.assertEqual(unknown.status_code, known.status_code)
                self.assertEqual(unknown.json()["data"], known.json()["data"])
                PasswordResetChallenge.objects.all().delete()
        self.assertEqual(len(mail.outbox), 3)

    def test_invalid_password_and_non_ascii_code_leave_password_unchanged(self):
        self.send()
        self.assertEqual(self.confirm(self.code(), password="short").status_code, 400)
        self.assertEqual(self.confirm("１２３４５６").status_code, 400)
        self.assertEqual(self.confirm(self.code()).status_code, 200)

    def test_disabled_account_is_not_enabled_by_reset(self):
        User.objects.filter(pk=self.user.pk).update(account_status="DISABLED", is_active=False)
        self.send()
        self.assertEqual(self.confirm(self.code()).status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.account_status, "DISABLED")
        self.assertFalse(self.user.is_active)

    def test_reset_requires_csrf(self):
        client = Client(enforce_csrf_checks=True)
        for action in ("request", "resend", "confirm"):
            response = client.post(
                f"/api/v2/auth/password-reset/{action}",
                {},
                content_type="application/json",
                HTTP_X_PORTAL="USER",
                **PROXY_HEADERS,
            )
            self.assertEqual(response.status_code, 403)
