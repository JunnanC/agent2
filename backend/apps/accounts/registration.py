import hashlib
import hmac
import math
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .errors import (
    AccountAlreadyExists,
    EmailServiceUnavailable,
    InvalidVerificationCode,
    PortalAccessDenied,
    RateLimited,
    StudentNumberAlreadyUsed,
    VerificationAttemptsExceeded,
)
from .models import PendingRegistration, TeacherQualification, TeacherQualificationEvent, User
from .security import (
    normalize_email,
    normalize_student_number,
    normalize_username,
    validate_new_password,
)
from .services import ActorContext, _record_qualification_change, create_user_with_password_hash


def _digest(email: str, role: str, code: str) -> str:
    return hmac.new(
        settings.SECRET_KEY.encode(),
        f"registration-code:{email}:{role}:{code}".encode(),
        hashlib.sha256,
    ).hexdigest()


def _send_code(pending: PendingRegistration) -> None:
    now = timezone.now()
    if pending.last_sent_at:
        remaining = settings.REGISTRATION_CODE_COOLDOWN_SECONDS - (
            now - pending.last_sent_at
        ).total_seconds()
        if remaining > 0:
            raise RateLimited(
                detail={"retry_after": math.ceil(remaining)},
                message="验证码发送过于频繁，请稍后重试",
            )
    code = f"{secrets.randbelow(1_000_000):06d}"
    while hmac.compare_digest(pending.token_hash, _digest(pending.email, pending.role, code)):
        code = f"{secrets.randbelow(1_000_000):06d}"
    pending.token_hash = _digest(pending.email, pending.role, code)
    pending.expires_at = now + timedelta(seconds=settings.REGISTRATION_CODE_TTL_SECONDS)
    pending.last_sent_at = now
    pending.failed_attempts = 0
    pending.save()
    try:
        sent = send_mail(
            "平台注册邮箱验证码",
            f"您的注册验证码是：{code}\n"
            f"有效时间为 {settings.REGISTRATION_CODE_TTL_SECONDS} 秒。"
            "请在注册页面输入验证码完成注册。\n如非本人操作，请忽略此邮件。",
            settings.DEFAULT_FROM_EMAIL,
            [pending.email],
            fail_silently=False,
        )
        if sent != 1:
            raise EmailServiceUnavailable()
    except Exception as exc:
        raise EmailServiceUnavailable() from exc


@transaction.atomic
def start_registration(
    *,
    email: str,
    username: str,
    display_name: str,
    password: str,
    role: str,
    student_number: str | None = None,
) -> None:
    validate_new_password(password)
    email = normalize_email(email)
    username = normalize_username(username)
    if User.objects.filter(email=email).exists():
        return
    if User.objects.filter(Q(username=username) | Q(student_number=username)).exists():
        raise AccountAlreadyExists(detail={"username": "already_used"})
    if role == User.RegistrationRole.STUDENT:
        student_number = normalize_student_number(student_number or "")
        if User.objects.filter(
            Q(student_number=student_number) | Q(username=student_number)
        ).exists():
            raise StudentNumberAlreadyUsed()
    elif student_number is not None:
        raise PortalAccessDenied()
    mailer = settings.MAILERS["default"]
    if (
        mailer["BACKEND"] == "django.core.mail.backends.smtp.EmailBackend"
        and not mailer["OPTIONS"]["host"]
    ):
        raise EmailServiceUnavailable()
    pending, _created = PendingRegistration.objects.select_for_update().get_or_create(
        email=email,
        defaults={
            "username": username,
            "student_number": student_number,
            "display_name": display_name.strip(),
            "password_hash": make_password(password),
            "role": role,
            "token_hash": secrets.token_hex(32),
            "expires_at": timezone.now(),
        },
    )
    # A fresh registration can replace an expired/older application, including its portal.
    # _send_code still checks the shared mailbox cooldown before persisting these changes.
    pending.role = role
    pending.username = username
    pending.student_number = student_number
    pending.display_name = display_name.strip()
    pending.password_hash = make_password(password)
    _send_code(pending)


@transaction.atomic
def resend_registration_code(*, email: str, role: str) -> None:
    email = normalize_email(email)
    if User.objects.filter(email=email).exists():
        return
    pending = PendingRegistration.objects.select_for_update().filter(email=email, role=role).first()
    if pending is not None:
        _send_code(pending)


def complete_registration(*, email: str, code: str, role: str, context: ActorContext) -> User:
    # Raise invalid-code errors after leaving atomic so failed attempts are committed.
    error: InvalidVerificationCode | VerificationAttemptsExceeded
    with transaction.atomic():
        pending = PendingRegistration.objects.select_for_update().filter(
            email=normalize_email(email), role=role
        ).first()
        if pending is None or pending.last_sent_at is None or pending.expires_at <= timezone.now():
            raise InvalidVerificationCode()
        if pending.failed_attempts >= settings.REGISTRATION_CODE_MAX_ATTEMPTS:
            raise VerificationAttemptsExceeded()
        if not hmac.compare_digest(pending.token_hash, _digest(pending.email, role, code)):
            pending.failed_attempts += 1
            pending.save(update_fields=["failed_attempts"])
            error = (
                VerificationAttemptsExceeded()
                if pending.failed_attempts >= settings.REGISTRATION_CODE_MAX_ATTEMPTS
                else InvalidVerificationCode()
            )
        else:
            return _create_registered_user(pending=pending, role=role, context=context)
    raise error


def _create_registered_user(
    *, pending: PendingRegistration, role: str, context: ActorContext
) -> User:
    user = create_user_with_password_hash(
        email=pending.email,
        username=pending.username,
        display_name=pending.display_name,
        password_hash=pending.password_hash,
        context=context,
        registration_role=role,
        student_number=pending.student_number,
    )
    if role == User.RegistrationRole.TEACHER:
        qualification = TeacherQualification.objects.create(
            user=user,
            status=TeacherQualification.Status.PENDING,
            granted_at=None,
            reason="Self registration pending review",
        )
        TeacherQualificationEvent.objects.create(
            qualification=qualification,
            from_status="",
            to_status=TeacherQualification.Status.PENDING,
            actor=user,
            reason=qualification.reason,
            trace_id=context.trace_id,
        )
        _record_qualification_change(qualification, "", context)
    pending.delete()
    return user
