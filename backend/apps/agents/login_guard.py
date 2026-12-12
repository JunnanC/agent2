"""The originating login, not just the user, authorizes asynchronous output."""

import time
from importlib import import_module
from typing import Any

from django.conf import settings
from django.http import HttpRequest

from apps.accounts.authentication import (
    SESSION_ABSOLUTE_EXPIRES_AT,
    SESSION_SECURITY_VERSION,
    SESSION_USER_ID,
)
from apps.accounts.models import User


class LoginEnded(Exception):
    """Normal cancellation: never retry generation or create a failure message."""


def user_login_snapshot(user: User) -> dict[str, Any]:
    return {"security_version": user.security_version,
            "last_login_at": user.last_login_at.isoformat() if user.last_login_at else None}


def request_login_snapshot(request: HttpRequest) -> dict[str, Any]:
    return {**user_login_snapshot(request.user),
            "session_key": request.session.session_key,
            "absolute_expires_at": request.session.get(SESSION_ABSOLUTE_EXPIRES_AT, 0)}


def login_valid(user_id: int, snapshot: dict[str, Any]) -> bool:
    user = User.objects.filter(pk=user_id).first()
    if not user or user.account_status != User.AccountStatus.ACTIVE:
        return False
    if user_login_snapshot(user) != {
        key: snapshot.get(key) for key in ("security_version", "last_login_at")
    }:
        return False
    if "session_key" in snapshot:
        if (not snapshot["session_key"]
                or snapshot.get("absolute_expires_at", 0) <= time.time()):
            return False
        store = import_module(settings.SESSION_ENGINE).SessionStore(snapshot["session_key"])
        data = store.load()  # fresh server lookup also observes logout and idle expiry
        if (data.get(SESSION_USER_ID) != user_id
                or data.get(SESSION_SECURITY_VERSION) != user.security_version
                or data.get(SESSION_ABSOLUTE_EXPIRES_AT, 0) <= time.time()):
            return False
    return True
