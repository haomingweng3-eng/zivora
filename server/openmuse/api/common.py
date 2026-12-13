from __future__ import annotations

import asyncio
import contextlib
import json
from collections.abc import AsyncIterator
from typing import Annotated, Any

from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel, Field, model_validator
from pydantic.json_schema import SkipJsonSchema
from work_agent_sdk import SRT, Session, Workspace

from openmuse import policy
from openmuse.db import Chat, User
from openmuse.nodes import device_snapshot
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


# JSON body only. A location label (e.g. "cloud") is not a node identity.
_TARGET_ALIASES = {"target", "target_id", "targetId", "executionTarget", "execution_target_id", "executionTargetId"}
_TargetName = Annotated[str, Field(strict=True, min_length=1, max_length=64)]


async def _target_body_only(request: Request) -> None:
    if request.query_params.keys() & (_TARGET_ALIASES | {"execution_target"}):
        raise HTTPException(422, "请只在 JSON 请求体中使用 execution_target 指定工作电脑。")


TARGET_BODY_ONLY = [Depends(_target_body_only)]


class TargetRequest(BaseModel):
    """An optional assertion about the current pin. Never routes or grants access."""

    execution_target: _TargetName | SkipJsonSchema[None] = Field(
        default_factory=lambda: None,
        description="Optional exact name from GET /api/device. Omit for the normal path; never send null.",
    )

    @model_validator(mode="before")
    @classmethod
    def _reject_ambiguous_target(cls, values):
        if isinstance(values, dict):
            # Keep old non-target extensions compatible, but do not silently
            # discard an explicit request for a different machine.
            if values.keys() & _TARGET_ALIASES:
                raise ValueError("指定工作电脑只能使用 execution_target。")
            if "execution_target" in values and values["execution_target"] is None:
                raise ValueError("工作电脑标识不能为 null；未指定时请省略 execution_target。")
        return values

    async def check_target(self, user: User, chat: Chat | None = None) -> Session | None:
        if self.execution_target is None:
            return None
        state = app_state()
        pin = execution_target(user, state.settings)
        if self.execution_target != pin["node"]:
            raise HTTPException(409, "所选工作电脑与当前授权不符，本次请求未执行。")
        snapshot = await device_snapshot(user)
        if snapshot["connection"] != "online":
            raise HTTPException(409, "所选工作电脑未配对、离线或已暂停，本次请求未执行。")
        # Check the intersection of live availability, current permissions and
        # the existing session's resources, without binding or opening anything.
        resources = [
            name for capability, name in (("screen", "computer"), ("browser", "browser"), ("workspace", "workspace"))
            if snapshot["capabilities"][capability] and user.settings.get(name, True)
        ]
        if not resources:
            raise HTTPException(409, "所选工作电脑当前没有可用的授权能力，本次请求未执行。")
        session = None
        if chat is not None:
            if chat.member_ids:
                raise HTTPException(409, "群聊成员使用独立工作区，暂不能指定工作电脑。")
            session = await open_session(chat)
            if not same_target((await session.info()).metadata, user, state.settings):
                raise HTTPException(409, "对话绑定的工作电脑已变更，请新建对话。")
            for name in resources:
                if await session.resource_allowed(name):
                    break
            else:
                raise HTTPException(409, "对话原有的工作电脑资源已不可用，本次请求未执行。")

        # Pairing can rotate under the same alias while the snapshot is pending.
        current = state.db.user(user.id)
        if (current is None or current.settings != user.settings
                or execution_target(current, state.settings) != pin):
            raise HTTPException(409, "工作电脑授权已变更，请重新确认后再试。")
        return session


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
