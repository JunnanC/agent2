from datetime import timedelta
from uuid import UUID, uuid4

from django.contrib.auth.hashers import is_password_usable, make_password
from django.core.signing import BadSignature, Signer
from django.db import transaction
from django.utils import timezone

from apps.accounts.errors import InvalidVerificationToken, PortalAccessDenied
from apps.accounts.models import User
from apps.accounts.security import validate_new_password
from apps.accounts.services import ActorContext, _audit
from apps.core.concurrency import compare_and_swap

from .errors import ContentStateConflict
from .models import Enrollment, EnrollmentImportItem


def _signer() -> Signer:
    return Signer(salt="student-roster-activation-v1")


def activation_pending(item: EnrollmentImportItem) -> bool:
    if (
        not item.activation_nonce
        or not item.activation_expires_at
        or not item.enrollment
        or item.enrollment.status != Enrollment.Status.ACTIVE
    ):
        return False
    student = item.enrollment.student
    return student.is_active and not is_password_usable(student.password)


def readable_activation(item: EnrollmentImportItem) -> str | None:
    if (
        not item.activation_nonce
        or not item.activation_expires_at
        or not activation_pending(item)
        or item.activation_expires_at <= timezone.now()
    ):
        return None
    return _signer().sign(item.activation_nonce.hex)


@transaction.atomic
def renew_activation(
    *, job_id: str, course_id: str, actor: User, row_no: int, portal: str = "TEACHING"
) -> None:
    from .selectors import require_enrollment_manager

    if portal != "PLATFORM":
        raise PortalAccessDenied()

    item = (
        EnrollmentImportItem.objects.select_for_update()
        .filter(
            job__public_id=job_id,
            job__course__public_id=course_id,
            job__created_by=actor,
            row_no=row_no,
        )
        .first()
    )
    if (
        not item
        or not activation_pending(item)
        or not item.activation_expires_at
        or item.activation_expires_at > timezone.now()
    ):
        raise ContentStateConflict(detail={"activation": "not_renewable"})
    require_enrollment_manager(course=item.job.course, actor=actor, portal=portal)
    compare_and_swap(
        EnrollmentImportItem,
        pk=item.pk,
        expected_version=item.row_version,
        changes={
            "activation_nonce": uuid4(),
            "activation_expires_at": timezone.now() + timedelta(days=7),
        },
    )


@transaction.atomic
def activate_student(
    *, student_number: str, code: str, password: str, context: ActorContext
) -> None:
    from apps.accounts.student_activation import PREFIX, activate_platform_student

    if code.startswith(PREFIX):
        activate_platform_student(
            student_number=student_number, code=code, password=password, context=context
        )
        return
    try:
        nonce = UUID(hex=_signer().unsign(code))
    except (BadSignature, ValueError) as exc:
        raise InvalidVerificationToken() from exc
    item = EnrollmentImportItem.objects.select_for_update().filter(activation_nonce=nonce).first()
    if (
        not item
        or not item.enrollment_id
        or not item.activation_expires_at
        or item.activation_expires_at <= timezone.now()
    ):
        raise InvalidVerificationToken()
    enrollment = Enrollment.objects.select_for_update().get(pk=item.enrollment_id)
    student = User.objects.select_for_update().get(pk=enrollment.student_id)
    if (
        enrollment.status != Enrollment.Status.ACTIVE
        or student.student_number != student_number
        or student.registration_role != User.RegistrationRole.STUDENT
        or not student.is_active
        or is_password_usable(student.password)
    ):
        raise InvalidVerificationToken()
    validate_new_password(password)
    compare_and_swap(
        User,
        pk=student.pk,
        expected_version=student.row_version,
        changes={
            "password": make_password(password),
            "security_version": student.security_version + 1,
        },
    )
    _audit(
        ActorContext(
            student.public_id,
            context.portal,
            context.trace_id,
            context.client_ip,
            context.user_agent,
        ),
        action="account.student.activate",
        target_type="account",
        target_ref=student.public_id,
    )
