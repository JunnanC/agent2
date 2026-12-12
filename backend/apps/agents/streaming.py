"""Ephemeral generation snapshots; final messages remain append-only database facts."""

import asyncio
import json
import time
from collections.abc import AsyncIterator

from asgiref.sync import sync_to_async
from django.core.cache import caches

from apps.accounts.models import User

from .login_guard import login_valid
from .models import AgentMessage
from .selectors import can_start_session, current_messages, session_for_user


def write_snapshot(message_id: str, body: str) -> None:
    caches["lab_runtime"].set(f"agent-stream:{message_id}", body, timeout=600)


def clear_snapshot(message_id: str) -> None:
    caches["lab_runtime"].delete(f"agent-stream:{message_id}")


def read_snapshot(*, actor: User, session_id: str, message_id: str) -> tuple[str, bool]:
    session = session_for_user(actor=actor, session_id=session_id)
    if not current_messages(session).filter(public_id=message_id).exists():
        return "", True
    if not can_start_session(session=session):
        return "", True
    reply = AgentMessage.objects.filter(
        session=session, reply_to__public_id=message_id, role="ASSISTANT",
    ).first()
    if reply:
        return reply.body, True
    return caches["lab_runtime"].get(f"agent-stream:{message_id}") or "", False


async def message_events(
    *, actor: User, session_id: str, message_id: str,
    login_snapshot: dict | None = None,
) -> AsyncIterator[str]:
    previous = None
    started = time.monotonic()
    yield ": stream-ready\n\n"
    while time.monotonic() - started < 50:
        if login_snapshot is not None and not await sync_to_async(login_valid)(
            actor.pk, login_snapshot,
        ):
            await sync_to_async(clear_snapshot)(message_id)
            yield "event: session-ended\ndata: {}\n\n"
            return
        body, done = await sync_to_async(read_snapshot)(
            actor=actor, session_id=session_id, message_id=message_id,
        )
        if login_snapshot is not None and not await sync_to_async(login_valid)(
            actor.pk, login_snapshot,
        ):
            await sync_to_async(clear_snapshot)(message_id)
            yield "event: session-ended\ndata: {}\n\n"
            return
        if body != previous:
            yield f"event: snapshot\ndata: {json.dumps({'body': body}, ensure_ascii=False)}\n\n"
            previous = body
        if done:
            yield "event: done\ndata: {}\n\n"
            return
        yield ": heartbeat\n\n"
        await asyncio.sleep(0.25)
