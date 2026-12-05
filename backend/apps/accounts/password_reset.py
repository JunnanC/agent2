import hashlib
import hmac
import math
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone

from apps.core.concurrency import compare_and_swap

from .errors import (
    EmailServiceUnavailable,
    PasswordResetAttemptsExceeded,
    PasswordResetInvalid,
    RateLimited,
)
from .models import PasswordResetChallenge, User
from .security import normalize_email, validate_new_password


def _digest(email: str, code: str) -> str:
    return hmac.new(
        settings.SECRET_KEY.encode(),
        f"password-reset:{email}:{code}".encode(),
        hashlib.sha256,
    ).hexdigest()


def _send(challenge: PasswordResetChallenge) -> None:
    now = timezone.now()
    if challenge.last_sent_at:
        remaining = (
            settings.REGISTRATION_CODE_COOLDOWN_SECONDS
            - (now - challenge.last_sent_at).total_seconds()
        )
        if remaining > 0:
            raise RateLimited(
                detail={"retry_after": math.ceil(remaining)},
                message="验证码发送过于频繁，请稍后重试",
            )
    code = f"{secrets.randbelow(1_000_000):06d}"
    while hmac.compare_digest(challenge.token_hash, _digest(challenge.email, code)):
        code = f"{secrets.randbelow(1_000_000):06d}"
    challenge.token_hash = _digest(challenge.email, code)
    challenge.expires_at = now + timedelta(seconds=settings.REGISTRATION_CODE_TTL_SECONDS)
    challenge.last_sent_at = now
    challenge.failed_attempts = 0
    challenge.save(update_fields=["token_hash", "expires_at", "last_sent_at", "failed_attempts"])
    try:
        sent = send_mail(
            "平台注册密码重置验证码",
            f"您的密码重置验证码是：{code}\n"
            f"有效时间为 {settings.REGISTRATION_CODE_TTL_SECONDS} 秒。\n"
            "如非本人操作，请忽略此邮件。",
            settings.DEFAULT_FROM_EMAIL,
            [challenge.email],
            fail_silently=False,
        )
        if sent != 1:
            raise EmailServiceUnavailable()
    except Exception as exc:
        # The enclosing transaction restores the previous challenge on failure.
        raise EmailServiceUnavailable() from exc


@transaction.atomic
def request_password_reset(*, email: str) -> None:
    email = normalize_email(email)
    user = User.objects.filter(email=email).first()
    if user is None:
        return
    challenge, _ = PasswordResetChallenge.objects.select_for_update().get_or_create(
        email=email,
        defaults={"token_hash": secrets.token_hex(32), "expires_at": timezone.now()},
    )
    _send(challenge)


@transaction.atomic
def resend_password_reset(*, email: str) -> None:
    email = normalize_email(email)
    challenge = PasswordResetChallenge.objects.select_for_update().filter(email=email).first()
    if challenge is not None and User.objects.filter(email=email).exists():
        _send(challenge)


def complete_password_reset(*, email: str, code: str, new_password: str) -> None:
    validate_new_password(new_password)
    email = normalize_email(email)
    # Commit failed attempts before raising, as in email registration verification.
    error: PasswordResetInvalid | PasswordResetAttemptsExceeded
    with transaction.atomic():
        challenge = PasswordResetChallenge.objects.select_for_update().filter(email=email).first()
        if challenge is None or challenge.expires_at <= timezone.now():
            raise PasswordResetInvalid()
        if challenge.failed_attempts >= settings.REGISTRATION_CODE_MAX_ATTEMPTS:
            raise PasswordResetAttemptsExceeded()
        if not hmac.compare_digest(challenge.token_hash, _digest(email, code)):
            challenge.failed_attempts += 1
            challenge.save(update_fields=["failed_attempts"])
            error = (
                PasswordResetAttemptsExceeded()
                if challenge.failed_attempts >= settings.REGISTRATION_CODE_MAX_ATTEMPTS
                else PasswordResetInvalid()
            )
        else:
            user = User.objects.select_for_update().filter(email=email).first()
            if user is None:
                raise PasswordResetInvalid()
            compare_and_swap(
                User,
                pk=user.pk,
                expected_version=user.row_version,
                changes={
                    "password": make_password(new_password),
                    "security_version": user.security_version + 1,
                },
            )
            challenge.delete()
            return
    raise error
