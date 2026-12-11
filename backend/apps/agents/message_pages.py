"""Stable login-scoped pages; the response never silently truncates history."""

import json
from typing import Any

from django.core import signing
from django.db.models import Max

from apps.accounts.models import User
from apps.core.errors import StateConflict

from .selectors import can_start_session, current_messages, session_for_user
from .serializers import message_data

SALT = "agent-message-page-v1"
TARGET_BYTES = 96 * 1024


def message_page(*, actor: User, session_id: str, cursor: str = "") -> dict[str, Any]:
    session = session_for_user(actor=actor, session_id=session_id)
    if not can_start_session(session=session):
        from apps.core.errors import ResourceNotFound

        raise ResourceNotFound()
    rows = current_messages(session)
    scope = {"session": session_id, "login": actor.last_login_at.isoformat()
             if actor.last_login_at else None, "security_version": actor.security_version}
    after = 0
    upper = rows.aggregate(value=Max("pk"))["value"] or 0
    if cursor:
        try:
            state = signing.loads(cursor, salt=SALT)
            if state["scope"] != scope:
                raise ValueError("scope")
            after, upper = int(state["after"]), int(state["upper"])
            if not 0 <= after <= upper:
                raise ValueError("range")
        except (signing.BadSignature, ValueError, KeyError, TypeError) as exc:
            raise StateConflict(detail={"cursor": "invalid_or_login_changed"}) from exc
    pending = rows.filter(pk__gt=after, pk__lte=upper).order_by("pk")
    result: list[dict[str, Any]] = []
    size = 0
    for item in pending[:21]:
        data = message_data(item)
        # DRF's JSON encoder handles timestamps in the final response. This
        # conservative byte estimate is only a page boundary, never data loss.
        item_size = len(json.dumps(data, ensure_ascii=False, default=str).encode("utf8"))
        if result and (len(result) >= 20 or size + item_size > TARGET_BYTES):
            break
        result.append(data)
        size += item_size
        after = item.pk
    has_more = rows.filter(pk__gt=after, pk__lte=upper).exists()
    next_cursor = signing.dumps({"scope": scope, "after": after, "upper": upper}, salt=SALT)
    return {"rows": result, "pagination": {
        "version": 1, "order": "id_asc", "has_more": has_more,
        "next_cursor": next_cursor if has_more else None,
        "returned": len(result), "snapshot_total": rows.filter(pk__lte=upper).count(),
    }}
