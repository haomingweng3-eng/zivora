"""Manage Auto Review rules written in plain language.

Rules live in ``user.settings["approval_rules"]`` so the safety hook and the
settings UI read one source of truth.  This router only parses, validates and
stores them; it never executes a tool.
"""
from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from openmuse import policy
from openmuse.api.common import own_chat
from openmuse.auth import CurrentUser
from openmuse.db import User
from openmuse.state import app_state

router = APIRouter(prefix="/api/rules")


class RuleIn(BaseModel):
    text: str = Field(min_length=1, max_length=200)
    action: Literal["ask", "allow", "deny"] | None = None
    scope: Literal["global", "bot", "chat"] = "global"
    priority: int | None = Field(default=None, ge=-100, le=100)
    chat_id: str | None = None
    bot_id: str | None = None


class RulePatch(BaseModel):
    text: str | None = Field(default=None, min_length=1, max_length=200)
    action: Literal["ask", "allow", "deny"] | None = None
    priority: int | None = Field(default=None, ge=-100, le=100)
    enabled: bool | None = None


class SimulateIn(BaseModel):
    tool: str = Field(min_length=1, max_length=120)
    args: dict[str, Any] = Field(default_factory=dict)
    chat_id: str | None = None


def _rules(user: User) -> list[dict[str, Any]]:
    return [policy.normalize_rule(rule) for rule in (user.settings.get("approval_rules") or [])]


def _save(user: User, rules: list[dict[str, Any]]) -> User:
    return app_state().db.update_settings(user.id, {"approval_rules": rules[: policy.MAX_RULES]})


def _scope_targets(body: RuleIn, user: User) -> tuple[str | None, str | None]:
    chat_id = body.chat_id
    bot_id = body.bot_id
    if body.scope == "chat":
        if not chat_id:
            raise HTTPException(400, "选择对话范围时需要提供 chat_id。")
        chat = own_chat(user, chat_id)
        bot_id = bot_id or chat.bot_id
    elif body.scope == "bot":
        if not bot_id:
            raise HTTPException(400, "选择助手范围时需要提供 bot_id。")
        if app_state().db.bot(user.id, bot_id) is None:
            raise HTTPException(404, "助手不存在。")
    return chat_id, bot_id


def _public(user: User) -> dict[str, Any]:
    rules = _rules(user)
    return {
        "rules": rules,
        "count": len(rules),
        "limit": policy.MAX_RULES,
        "settings": {
            "auto_approve": bool(user.settings.get("auto_approve")),
            "confirm_shell": bool(user.settings.get("confirm_shell", True)),
            "confirm_submit": bool(user.settings.get("confirm_submit", True)),
        },
    }


@router.get("")
async def list_rules(user: User = CurrentUser):
    return _public(user)


@router.post("/parse")
async def parse_rule(body: RuleIn, user: User = CurrentUser):
    """Preview without saving, including the tool scope the sentence resolved to."""
    try:
        value = policy.natural_rule(body.text, action=body.action, scope=body.scope, priority=body.priority)
    except ValueError as error:
        raise HTTPException(400, str(error)) from None
    chat_id, bot_id = _scope_targets(body, user)
    return {"rule": value | {"chat_id": chat_id, "bot_id": bot_id},
            "matches_existing": any(policy.rule_signature(rule) == policy.rule_signature(value) for rule in _rules(user))}


@router.post("", status_code=201)
async def create_rule(body: RuleIn, user: User = CurrentUser):
    try:
        value = policy.natural_rule(body.text, action=body.action, scope=body.scope, priority=body.priority)
    except ValueError as error:
        raise HTTPException(400, str(error)) from None
    chat_id, bot_id = _scope_targets(body, user)
    value = {**value, "chat_id": chat_id, "bot_id": bot_id}
    updated = _save(user, policy.merge_rule(_rules(user), value))
    return {"rule": value, **_public(updated)}


@router.patch("/{rule_id}")
async def update_rule(rule_id: str, body: RulePatch, user: User = CurrentUser):
    rules = _rules(user)
    current = next((rule for rule in rules if rule["id"] == rule_id), None)
    if current is None:
        raise HTTPException(404, "规则不存在。")
    changes: dict[str, Any] = {}
    if body.text is not None:
        try:
            parsed = policy.natural_rule(body.text, action=body.action or current["action"],
                                         scope=current["scope"], priority=body.priority)
        except ValueError as error:
            raise HTTPException(400, str(error)) from None
        changes = parsed
    else:
        if body.action is not None:
            changes["action"] = body.action
        if body.priority is not None:
            changes["priority"] = body.priority
    if body.enabled is not None:
        changes["enabled"] = body.enabled
    value = policy.normalize_rule({**current, **changes, "id": rule_id, "created_at": current["created_at"]})
    remaining = [rule for rule in rules if rule["id"] != rule_id]
    updated = _save(user, policy.merge_rule(remaining, value))
    return {"rule": value, **_public(updated)}


@router.delete("/{rule_id}")
async def delete_rule(rule_id: str, user: User = CurrentUser):
    rules = _rules(user)
    if not any(rule["id"] == rule_id for rule in rules):
        raise HTTPException(404, "规则不存在。")
    updated = _save(user, policy.remove_rule(rules, rule_id))
    return _public(updated)


@router.post("/simulate")
async def simulate_rule(body: SimulateIn, user: User = CurrentUser):
    rules = _rules(user)
    chat_id = body.chat_id
    bot_id = None
    if chat_id:
        bot_id = own_chat(user, chat_id).bot_id
    scoped = policy.rules_for(rules, chat_id=chat_id, bot_id=bot_id)
    return policy.simulate(scoped, body.tool, body.args)
