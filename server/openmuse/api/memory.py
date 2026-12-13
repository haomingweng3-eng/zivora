"""User-controlled profile and private assistant memories."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, StringConstraints, field_validator

from openmuse.auth import CurrentUser
from openmuse.db import User
from openmuse.memory_tools import CREDENTIAL, _load_memories, _render_markdown, canonical_key, store_memory
from openmuse.state import app_state

router = APIRouter(prefix="/api")
Observation = Annotated[str, StringConstraints(min_length=1, max_length=4000)]


class MemoryCorrection(BaseModel):
    observations: list[Observation] = Field(min_length=1, max_length=100)
    revision: int | None = Field(default=None, ge=1)

    @field_validator("observations")
    @classmethod
    def safe_observations(cls, values: list[str]) -> list[str]:
        result = list(dict.fromkeys(value.strip() for value in values))
        if any(not value for value in result):
            raise ValueError("记忆内容不能为空")
        if any(CREDENTIAL.search(value) for value in result):
            raise ValueError("请勿在记忆中保存密码、密钥或访问令牌")
        return result


class MemoryEntry(BaseModel):
    key: str = Field(min_length=1, max_length=100)
    value: str = Field(min_length=1, max_length=1000)
    bot_id: str | None = None


class AutoMemory(BaseModel):
    enabled: bool


def _own_bot(user: User, bot_id: str | None) -> None:
    if bot_id is not None and app_state().db.bot(user.id, bot_id) is None:
        raise HTTPException(404, "找不到这个助手")


def _enabled(user: User) -> bool:
    return bool(user.settings.get("memory", True))


def _require_enabled(user: User) -> None:
    if not _enabled(user):
        raise HTTPException(409, {"code": "memory_disabled", "message": "长期记忆尚未开启"})


def _native_out(user: User, bot_id: str | None = None) -> dict:
    global_items = [{**item, "scope": "me"} for item in _load_memories(user.id)]
    bot_items = [{**item, "scope": "bot"} for item in _load_memories(user.id, bot_id)] if bot_id else []
    items = global_items + bot_items
    entities = [
        {"name": item["key"], "entityType": item["category"], "observations": [item["value"]],
         "updatedAt": item["updated_at"], "scope": item["scope"], "revision": item["revision"],
         "botId": bot_id if item["scope"] == "bot" else None}
        for item in items
    ]
    return {"enabled": True, "status": "native", "auto": user.settings.get("memory_auto", True),
            "entities": entities, "relations": [], "markdown": _render_markdown(items)}


def _existing(user: User, bot_id: str | None, name: str) -> dict:
    db = app_state().db
    key = db.memory_key(canonical_key(name))
    entry = next((item for item in _load_memories(user.id, bot_id) if db.memory_key(item["key"]) == key), None)
    if entry is None:
        raise HTTPException(404, "找不到这条记忆")
    return entry


@router.get("/memory")
async def memory(bot_id: str | None = None, user: User = CurrentUser):
    _own_bot(user, bot_id)
    if not _enabled(user):
        return {"enabled": False, "status": "disabled", "entities": [], "relations": [], "markdown": "",
                "message": "长期记忆尚未开启"}
    return _native_out(user, bot_id)


@router.patch("/memory/auto")
async def auto_memory(body: AutoMemory, user: User = CurrentUser):
    app_state().db.update_settings(user.id, {"memory_auto": body.enabled})
    return {"enabled": body.enabled}


@router.post("/memory/entities")
async def add_memory(body: MemoryEntry, user: User = CurrentUser):
    _own_bot(user, body.bot_id)
    _require_enabled(user)
    if not body.key.strip() or not body.value.strip() or CREDENTIAL.search(body.key + " " + body.value):
        raise HTTPException(422, "请输入有效的记忆内容，勿保存凭据")
    store_memory(user.id, body.bot_id, body.key.strip(), body.value.strip(), "偏好")
    return _native_out(user, body.bot_id)


@router.put("/memory/entities/{name:path}")
@router.patch("/memory/entities/{name:path}")
async def correct_memory(name: str, body: MemoryCorrection, bot_id: str | None = None, user: User = CurrentUser):
    _own_bot(user, bot_id)
    _require_enabled(user)
    entry = _existing(user, bot_id, name)
    value = "\n".join(body.observations)
    if store_memory(user.id, bot_id, entry["key"], value, entry["category"],
                    revision=body.revision or entry["revision"]) is None:
        raise HTTPException(409, "记忆已发生变化，请刷新后重试")
    return _native_out(user, bot_id)


@router.delete("/memory/entities/{name:path}")
async def forget_memory(name: str, bot_id: str | None = None, revision: int | None = None, user: User = CurrentUser):
    _own_bot(user, bot_id)
    _require_enabled(user)
    entry = _existing(user, bot_id, name)
    if not app_state().db.delete_memory(user.id, bot_id, entry["key"], revision if revision is not None else entry["revision"]):
        raise HTTPException(409, "记忆已发生变化，请刷新后重试")
    return {**_native_out(user, bot_id), "deleted": entry["key"]}
