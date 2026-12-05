import hashlib
import hmac
import re

from django.conf import settings
from django.http import HttpRequest
from redis import Redis

from .errors import (
    AuthenticationServiceUnavailable,
    PasswordInvalid,
    RateLimited,
    StudentNumberInvalid,
    UsernameInvalid,
)


def normalize_email(value: str) -> str:
    return value.strip().casefold()


def normalize_username(value: str) -> str:
    username = value.strip()
    if not re.fullmatch(r"[\u4e00-\u9fffA-Za-z0-9._-]{1,32}", username):
        raise UsernameInvalid()
    return username.casefold()


def normalize_student_number(value: str) -> str:
    number = value.strip().casefold()
    if not re.fullmatch(r"[a-z0-9._-]{3,32}", number):
        raise StudentNumberInvalid()
    return number


def validate_new_password(password: str) -> None:
    if len(password) < 12 or password.isdigit() or password.isalpha():
        raise PasswordInvalid(detail={"password": "至少 12 位，且同时包含字母和非字母字符"})


def identity_number_digest(value: str) -> str:
    normalized = "".join(value.split()).upper()
    return hmac.new(
        settings.IDENTITY_HMAC_KEY.encode(),
        normalized.encode(),
        hashlib.sha256,
    ).hexdigest()


def mask_identity_number(value: str) -> str:
    normalized = "".join(value.split())
    if len(normalized) <= 4:
        return "*" * len(normalized)
    return f"{normalized[:2]}{'*' * (len(normalized) - 4)}{normalized[-2:]}"


def client_ip(request: HttpRequest) -> str:
    forwarded = request.headers.get("X-Forwarded-For", "")
    if forwarded:
        return forwarded.split(",", maxsplit=1)[0].strip()
    return request.META.get("REMOTE_ADDR", "")


def opaque_login_subject(identifier: str, ip_address: str, portal: str) -> str:
    value = f"{portal}:{normalize_email(identifier)}:{ip_address}"
    return hmac.new(
        settings.AUDIT_IP_HASH_SALT.encode(),
        value.encode(),
        hashlib.sha256,
    ).hexdigest()


def _redis_client() -> Redis:
    return Redis.from_url(settings.REDIS_URL, decode_responses=True)


def check_login_rate_limit(
    *, identifier: str, ip_address: str, portal: str, client: Redis | None = None
) -> str:
    subject = opaque_login_subject(identifier, ip_address, portal)
    key = f"auth:login:{subject}"
    redis_client = client or _redis_client()
    try:
        pipeline = redis_client.pipeline(transaction=True)
        pipeline.incr(key)
        pipeline.expire(key, settings.LOGIN_RATE_LIMIT_WINDOW_SECONDS)
        count, _ = pipeline.execute()
    except Exception as exc:
        raise AuthenticationServiceUnavailable() from exc
    if int(count) > settings.LOGIN_RATE_LIMIT_ATTEMPTS:
        raise RateLimited(detail={"retry_after": settings.LOGIN_RATE_LIMIT_WINDOW_SECONDS})
    return key


def clear_login_rate_limit(key: str, *, client: Redis | None = None) -> None:
    redis_client = client or _redis_client()
    try:
        redis_client.delete(key)
    except Exception:
        return


def check_registration_rate_limit(*, email: str, ip_address: str) -> None:
    keys = [
        ("ip", ip_address, 10),
        ("email", normalize_email(email), 3),
    ]
    try:
        client = _redis_client()
        pipeline = client.pipeline(transaction=True)
        for kind, value, _limit in keys:
            digest = hmac.new(
                settings.AUDIT_IP_HASH_SALT.encode(), value.encode(), hashlib.sha256
            ).hexdigest()
            key = f"auth:register:{kind}:{digest}"
            pipeline.incr(key)
            pipeline.expire(key, 3600, nx=True)
        results = pipeline.execute()
    except Exception as exc:
        raise AuthenticationServiceUnavailable() from exc
    if any(int(results[index * 2]) > limit for index, (_, _, limit) in enumerate(keys)):
        raise RateLimited(
            detail={"retry_after": 3600}, message="验证码发送次数过多，请稍后重试"
        )
