"""Course-independent activation for platform-provisioned student accounts."""

from datetime import timedelta
from uuid import UUID, uuid4

from django.contrib.auth.hashers import is_password_usable, make_password
from django.core.signing import BadSignature, Signer
from django.db import transaction
from django.utils import timezone

from apps.core.concurrency import compare_and_swap

from .errors import InvalidVerificationToken
from .models import StudentAccountActivation, User
from .security import validate_new_password
from .services import ActorContext, _audit

PREFIX = "student."


def issue_student_activation(user: User, context: ActorContext, class_name: str) -> dict:
    activation = StudentAccountActivation.objects.create(
        user=user,
        created_by=User.objects.get(public_id=context.actor_ref),
        nonce=uuid4(),
        expires_at=timezone.now() + timedelta(days=7),
        class_name=class_name,
    )
    return {
        "activation_code": PREFIX
        + Signer(salt="platform-student-activation-v1").sign(activation.nonce.hex),
        "activation_expires_at": activation.expires_at.isoformat(),
    }


@transaction.atomic
def activate_platform_student(
    *, student_number: str, code: str, password: str, context: ActorContext
) -> None:
    try:
        nonce = UUID(hex=Signer(salt="platform-student-activation-v1").unsign(code[len(PREFIX) :]))
    except (BadSignature, ValueError) as exc:
        raise InvalidVerificationToken() from exc
    activation = StudentAccountActivation.objects.select_for_update().filter(nonce=nonce).first()
    if not activation or activation.used_at or activation.expires_at <= timezone.now():
        raise InvalidVerificationToken()
    user = User.objects.select_for_update().get(pk=activation.user_id)
    if (
        user.student_number != student_number
        or not user.is_active
        or user.registration_role != User.RegistrationRole.STUDENT
        or is_password_usable(user.password)
    ):
        raise InvalidVerificationToken()
    validate_new_password(password)
    compare_and_swap(
        User,
        pk=user.pk,
        expected_version=user.row_version,
        changes={
            "password": make_password(password),
            "security_version": user.security_version + 1,
        },
    )
    activation.used_at = timezone.now()
    activation.save(update_fields=["used_at"])
    _audit(
        ActorContext(
            user.public_id, context.portal, context.trace_id, context.client_ip, context.user_agent
        ),
        action="account.student.activate",
        target_type="account",
        target_ref=user.public_id,
    )
