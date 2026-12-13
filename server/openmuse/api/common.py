from __future__ import annotations

import asyncio
import contextlib
import json
from collections.abc import AsyncIterator
from typing import Any

from fastapi import HTTPException
from work_agent_sdk import SRT, Session, Workspace

from openmuse import policy
from openmuse.db import Chat, User
from openmuse.resources import execution_target, local_srt_binary, same_target, session_resources
from openmuse.state import app_state


def own_chat(user: User, chat_id: str) -> Chat:
    db = app_state().db
    chat = db.chat(chat_id)
    if chat is None or chat.user_id != user.id or db.delegation_for_chat(chat_id):
        raise HTTPException(404, "Chat not found")
    return chat


async def open_session(chat: Chat) -> Session:
    runner = app_state().runner
    assert runner is not None
    try:
        return await runner.session(chat.id)
    except KeyError:
        raise HTTPException(404, "Chat not found") from None


def expired_approval(item) -> bool:
    if item.type != "Approval" or item.answered_by != "user":
        return False
    detail = item.data.get("detail")
    expiry = detail.get("expires_at") if isinstance(detail, dict) else None
    return type(expiry) in (int, float) and 0 < expiry <= policy.time.time()


async def current_requests(session: Session) -> list:
    """Settle expired approvals on observation, including after a restart."""
    pending = await session.pending()
    stale = [item for item in pending if expired_approval(item)]
    if not stale:
        return pending
    for item in stale:
        # The SDK supplied the owning ID from this chat's session tree.
        try:
            owner = session if item.session_id == session.id else await app_state().runner.session(item.session_id)
        except KeyError:
            continue  # Child removed between listing and expiry.
        await owner.expire_approval(item.id, deadline_step=policy.APPROVAL_STEP, now=policy.time.time())
    return [item for item in await session.pending() if not expired_approval(item)]


async def create_chat(user: User, title: str, *, hidden: bool = False, bot_id: str | None = None, metadata: dict | None = None, member_ids: list[str] | None = None) -> Chat:
    state = app_state()
    assert state.runner is not None and state.relay is not None
    session_metadata = {**(metadata or {}), "user_id": user.id, "node": state.settings.node}
    if metadata and metadata.get("delegation_job"):
        path = state.settings.data_dir / "delegation-workspaces" / str(user.id) / metadata["delegation_job"]
        path.mkdir(parents=True, exist_ok=True, mode=0o700)
        resources = {"workspace": Workspace(str(path.resolve()), node="local", sandbox=SRT(binary=local_srt_binary()))}
    else:
        if not hidden and bot_id is None:
            bot_id = state.db.ensure_default_bot(user.id)["id"]
        resources = session_resources(user, state.settings, bot_id)
        session_metadata["execution_target"] = execution_target(user, state.settings)
    session = await state.runner.new_session(
        "openmuse",
        resources=resources,
        metadata=session_metadata,
    )
    chat = state.db.add_chat(session.id, user.id, title, hidden=hidden, bot_id=bot_id, member_ids=member_ids or [])
    state.relay.track_chat(chat.id, user.id)
    return chat


async def utility_chat(user: User) -> Chat:
    state = app_state()
    db = state.db
    if user.utility_chat:
        chat = db.chat(user.utility_chat)
        if chat is not None:
            session = await open_session(chat)
            info = await session.info()
            if (same_target(info.metadata, user, state.settings)
                    and info.metadata.get("utility_profile") == int(user.settings.get("browser_profile") or 1)):
                return chat
    chat = await create_chat(user, "Remote control", hidden=True,
                             metadata={"utility_profile": int(user.settings.get("browser_profile") or 1)})
    db.set_utility_chat(user.id, chat.id)
    return chat


def sse(data: dict[str, Any], event_id: int | None = None) -> str:
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    prefix = f"id: {event_id}\n" if event_id is not None else ""
    return f"{prefix}data: {text}\n\n"


async def with_heartbeat(source: AsyncIterator[str], interval: float = 15) -> AsyncIterator[str]:
    queue: asyncio.Queue = asyncio.Queue(maxsize=200)
    done = object()

    async def pump() -> None:
        try:
            async for item in source:
                await queue.put(item)
        finally:
            await queue.put(done)

    task = asyncio.create_task(pump())
    try:
        while True:
            try:
                item = await asyncio.wait_for(queue.get(), interval)
            except TimeoutError:
                yield ": ping\n\n"
                continue
            if item is done:
                break
            yield item
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await task
