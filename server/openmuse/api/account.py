from __future__ import annotations

import os
import time
from typing import Any
from collections import defaultdict, deque

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from work_agent_sdk import Device

from openmuse.auth import EMAIL, CurrentUser, check_password, hash_password, issue_token, request_token, token_digest
from openmuse.db import BOOLEAN_SETTINGS, User
from openmuse.nodes import LOCAL, local_mode, online
from openmuse.state import app_state

router = APIRouter(prefix="/api")

_attempts: dict[str, deque] = defaultdict(deque)


def _throttle(email: str) -> None:
    now = time.time()
    attempts = _attempts[email]
    while attempts and now - attempts[0] > 300:
        attempts.popleft()
    if len(attempts) >= 10:
        raise HTTPException(429, "Too many attempts. Try again in a few minutes.")
    attempts.append(now)


class RegisterIn(BaseModel):
    email: str = Field(max_length=200)
    password: str = Field(min_length=8, max_length=200)
    name: str = Field(default="", max_length=60)


class LoginIn(BaseModel):
    email: str = Field(max_length=200)
    password: str = Field(max_length=200)


def device_summary(user: User) -> dict:
    if local_mode():
        return {"name": LOCAL, "paired": True, "online": online(user), "mode": "local"}
    return {
        "name": user.device,
        "paired": user.device_paired_at is not None,
        "paired_at": user.device_paired_at,
        "online": online(user),
        "mode": "device",
    }


def me(user: User) -> dict:
    settings = app_state().settings
    return {"user": user.public(), "settings": user.settings, "device": device_summary(user),
            "reasoning_effort": settings.flash_effort, "dictation": os.getenv("ZIVORA_DESKTOP") != "1"}


@router.post("/auth/register")
async def register(body: RegisterIn):
    email = body.email.strip().lower()
    if not EMAIL.match(email):
        raise HTTPException(400, "Enter a valid email address")
    state = app_state()
    if state.db.user_by_email(email) is not None:
        raise HTTPException(409, "An account with this email already exists")

    name = body.name.strip() or email.split("@")[0]
    user = state.db.create_user(email, name, hash_password(body.password))
    assert state.runner is not None
    state.runner.nodes.add(Device(user.device, wait=20))
    return {"token": issue_token(user), **me(user)}


@router.post("/auth/login")
async def login(body: LoginIn):
    email = body.email.strip().lower()
    _throttle(email)
    found = app_state().db.user_by_email(email)
    if found is None or not check_password(body.password, found[1]):
        raise HTTPException(401, "Email or password is incorrect")
    _attempts.pop(email, None)
    return {"token": issue_token(found[0]), **me(found[0])}


@router.post("/auth/demo")
async def demo_login():
    """Local-demo shortcut: open the app without a password. Off unless explicitly enabled."""
    if os.environ.get("OPENMUSE_DEMO_OPEN", "").strip() != "1":
        raise HTTPException(404, "Not found")
    email = os.environ.get("OPENMUSE_DEMO_EMAIL", "").strip().lower()
    found = app_state().db.user_by_email(email) if email else None
    if found is None:
        raise HTTPException(404, "Demo account is not configured")
    return {"token": issue_token(found[0]), **me(found[0])}


@router.post("/auth/logout")
async def logout(request: Request, user: User = CurrentUser):
    token = request_token(request)
    if token:
        app_state().db.delete_token(token_digest(token))
    return {"ok": True}


@router.get("/me")
async def get_me(user: User = CurrentUser):
    return me(user)


class SettingsIn(BaseModel):
    attention: bool | None = None
    workspace: bool | None = None
    browser: bool | None = None
    computer: bool | None = None
    confirm_shell: bool | None = None
    confirm_submit: bool | None = None
    auto_approve: bool | None = None
    briefing_quiet: bool | None = None
    briefing_quiet_start: str | None = Field(default=None, pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    briefing_quiet_end: str | None = Field(default=None, pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")


@router.patch("/me/settings")
async def update_settings(body: SettingsIn, user: User = CurrentUser):
    allowed = {*BOOLEAN_SETTINGS, "briefing_quiet_start", "briefing_quiet_end", "attention"}
    changes = {key: value for key, value in body.model_dump().items() if key in allowed and value is not None}
    state = app_state()
    updated = state.db.update_settings(user.id, changes)
    if changes.get("attention") is False:
        state.db._run("DELETE FROM attention_events WHERE chat_id IN (SELECT id FROM chats WHERE user_id=?)", user.id)
        state.db._run("DELETE FROM briefings WHERE id LIKE 'attention_%' AND state='queued' AND chat_id IN (SELECT id FROM chats WHERE user_id=?)", user.id)
    if state.relay is not None:
        state.relay.notify(user.id, "device")
    return me(updated)


class AutoReviewInstructionsIn(BaseModel):
    """对应原版 AutoReviewInstructions：allow/block 句子列表 + 开关 + 模式。"""
    isEnabled: bool = True
    allowInstructions: list[str] = Field(default_factory=list)
    blockInstructions: list[str] = Field(default_factory=list)
    approvalMode: str = Field(default="auto_review", pattern=r"^(auto_review|read_only|run_everything)$")


def _clean_instructions(items: list[str]) -> list[str]:
    # 原版限制：单条 ≤1000 字符、最多 20 条、去重、保留原文顺序
    out: list[str] = []
    seen: set[str] = set()
    for raw in items:
        text = " ".join(str(raw).split())[:1000]
        if not text or text in seen:
            continue
        seen.add(text)
        out.append(text)
        if len(out) >= 20:
            break
    return out


NOTIFICATION_SOUNDS = ["ping-1", "ping-2", "ping-3", "ping-4", "ping-5", "none"]


@router.get("/me/notifications")
async def notifications(user: User = CurrentUser):
    """通知设置（对齐原版：可换提示音 ping-1..5、按 Bot 关通知）。"""
    from openmuse.scoped_settings import PERSONAL, scope_key, scoped

    settings = user.settings or {}
    # 读也要按作用域（之前只读平铺字段，导致写入桶里的值读不出来）
    scope = scope_key(scoped(settings, PERSONAL, "active_team_id"))
    return {
        "sound": scoped(settings, scope, "notification_sound") or "ping-1",
        "sounds": NOTIFICATION_SOUNDS,
        "muted_bots": list(scoped(settings, scope, "muted_bots") or []),
        "desktop": scoped(settings, scope, "notification_desktop", True),
        "scope": scope,
    }


class NotificationIn(BaseModel):
    sound: str | None = None
    desktop: bool | None = None
    mute_bot: str | None = None
    unmute_bot: str | None = None


@router.post("/me/notifications")
async def set_notifications(body: NotificationIn, user: User = CurrentUser):
    state = app_state()
    changes: dict[str, Any] = {}
    if body.sound is not None:
        if body.sound not in NOTIFICATION_SOUNDS:
            raise HTTPException(422, "未知提示音")
        changes["notification_sound"] = body.sound
    if body.desktop is not None:
        changes["notification_desktop"] = bool(body.desktop)
    if body.mute_bot or body.unmute_bot:
        muted = list((user.settings or {}).get("muted_bots") or [])
        if body.mute_bot and body.mute_bot not in muted:
            muted.append(body.mute_bot)
        if body.unmute_bot:
            muted = [b for b in muted if b != body.unmute_bot]
        changes["muted_bots"] = muted[:200]
    if changes:
        from openmuse.scoped_settings import scope_key, with_scoped

        from openmuse.scoped_settings import PERSONAL, scoped as _scoped

        active_team = _scoped(user.settings, PERSONAL, "active_team_id")
        scope = scope_key(active_team)
        merged = dict(user.settings or {})
        for key, value in changes.items():
            merged = with_scoped(merged, scope, key, value)
        user = state.db.update_settings(user.id, merged)
    return await notifications(user)


@router.get("/me/auto-review")
async def get_auto_review(user: User = CurrentUser):
    stored = user.settings.get("auto_review") or {}
    return {"isEnabled": bool(stored.get("isEnabled", True)),
            "allowInstructions": list(stored.get("allowInstructions") or []),
            "blockInstructions": list(stored.get("blockInstructions") or []),
            "approvalMode": stored.get("approvalMode") or "auto_review"}


@router.patch("/me/auto-review")
async def set_auto_review(body: AutoReviewInstructionsIn, user: User = CurrentUser):
    value = {
        "isEnabled": body.isEnabled,
        "allowInstructions": _clean_instructions(body.allowInstructions),
        "blockInstructions": _clean_instructions(body.blockInstructions),
        "approvalMode": body.approvalMode,
    }
    state = app_state()
    updated = state.db.update_settings(user.id, {"auto_review": value})
    if state.relay is not None:
        state.relay.notify(user.id, "device")
    return {"ok": True, "autoReview": value}


@router.post("/me/browser/reset")
async def reset_browser(user: User = CurrentUser):
    profile = int(user.settings.get("browser_profile") or 1) + 1
    return me(app_state().db.update_settings(user.id, {"browser_profile": profile}))


class ActiveScopeIn(BaseModel):
    team_id: str | None = None


@router.post("/me/active-scope")
async def set_active_scope(body: ActiveScopeIn, user: User = CurrentUser):
    """切换当前作用的团队（对齐 getActiveAccountScope 的 active scope）。"""
    state = app_state()
    from openmuse.scoped_settings import PERSONAL, scope_key, with_scoped

    merged = with_scoped(user.settings or {}, PERSONAL, "active_team_id", body.team_id or None)
    user = state.db.update_settings(user.id, merged)
    return {"active_scope": scope_key(body.team_id or None)}
