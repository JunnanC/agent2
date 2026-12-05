"""Ephemeral generation snapshots; final messages remain append-only database facts."""

import asyncio
import json
import time
from collections.abc import AsyncIterator

from asgiref.sync import sync_to_async
from django.core.cache import caches

from apps.accounts.models import User

from .models import AgentMessage
from .selectors import can_start_session, current_messages, session_for_user


def write_snapshot(message_id: str, body: str) -> None:
    caches["lab_runtime"].set(f"agent-stream:{message_id}", body, timeout=600)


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


async def message_events(*, actor: User, session_id: str, message_id: str) -> AsyncIterator[str]:
    previous = None
    started = time.monotonic()
    yield ": stream-ready\n\n"
    while time.monotonic() - started < 50:
        body, done = await sync_to_async(read_snapshot)(
            actor=actor, session_id=session_id, message_id=message_id,
        )
        if body != previous:
            yield f"event: snapshot\ndata: {json.dumps({'body': body}, ensure_ascii=False)}\n\n"
            previous = body
        if done:
            yield "event: done\ndata: {}\n\n"
            return
        yield ": heartbeat\n\n"
        await asyncio.sleep(0.25)
