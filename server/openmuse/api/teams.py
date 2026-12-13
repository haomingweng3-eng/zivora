"""团队（team）最小实现。

对齐原版从文案里读出的规则：
- 团队 Bot 与个人 Bot 是两种实体；
- 团队管理员是配置主体（隐私模式、网络白名单、公开分享开关）；
- 凭据按团队隔离。

本轮只做：teams / team_members（admin|member）/ bots.team_id / 管理员判定。
网络白名单、企业分享开关、Slack/Teams 接入留给后续。
"""
from __future__ import annotations

import json
import secrets
import time
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from openmuse.auth import CurrentUser
from openmuse.db import User
from openmuse.state import app_state

router = APIRouter(prefix="/api")

ROLE_ADMIN = "admin"
ROLE_MEMBER = "member"

SCHEMA = """
CREATE TABLE IF NOT EXISTS teams (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    admin_user_id INTEGER NOT NULL,
    settings TEXT NOT NULL DEFAULT '{}',
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS team_mcp_allowlist (
    team_id TEXT NOT NULL,
    connector_slug TEXT NOT NULL,
    created_at REAL NOT NULL,
    PRIMARY KEY (team_id, connector_slug)
);
CREATE TABLE IF NOT EXISTS team_members (
    team_id TEXT NOT NULL,
    user_id INTEGER NOT NULL,
    role TEXT NOT NULL DEFAULT 'member',
    created_at REAL NOT NULL,
    PRIMARY KEY (team_id, user_id)
);
"""


def _con():
    from openmuse import routines

    con = routines._connect(str(app_state().settings.database))
    con.executescript(SCHEMA)
    try:
        con.execute("ALTER TABLE bots ADD COLUMN team_id TEXT")
        con.commit()
    except Exception:  # noqa: BLE001 - 列已存在
        pass
    return con


def role_of(con, team_id: str, user_id: int) -> str | None:
    row = con.execute("SELECT role FROM team_members WHERE team_id = ? AND user_id = ?", (team_id, user_id)).fetchone()
    return row["role"] if row else None


class TeamIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)


@router.get("/teams")
async def list_teams(user: User = CurrentUser):
    con = _con()
    try:
        rows = [dict(r) for r in con.execute(
            "SELECT t.*, m.role AS my_role FROM teams t JOIN team_members m ON m.team_id = t.id "
            "WHERE m.user_id = ? ORDER BY t.created_at", (user.id,))]
        counts = {r["id"]: con.execute("SELECT COUNT(*) FROM team_members WHERE team_id = ?", (r["id"],)).fetchone()[0]
                  for r in rows}
    finally:
        con.close()
    for row in rows:
        row["members"] = counts.get(row["id"], 0)
        row["settings"] = json.loads(row.get("settings") or "{}")
    return {"teams": rows}


@router.post("/teams")
async def create_team(body: TeamIn, user: User = CurrentUser):
    con = _con()
    now = time.time()
    tid = "team_" + secrets.token_hex(6)
    try:
        con.execute("INSERT INTO teams (id, name, admin_user_id, settings, created_at) VALUES (?,?,?,?,?)",
                    (tid, body.name.strip(), user.id, "{}", now))
        con.execute("INSERT INTO team_members (team_id, user_id, role, created_at) VALUES (?,?,?,?)",
                    (tid, user.id, ROLE_ADMIN, now))
        con.commit()
    finally:
        con.close()
    return {"id": tid, "name": body.name, "my_role": ROLE_ADMIN}


@router.post("/teams/{team_id}/members")
async def add_member(team_id: str, user_id: int, role: str = ROLE_MEMBER, user: User = CurrentUser):
    """只有团队管理员能加人（对齐"管理员是配置主体"）。"""
    con = _con()
    try:
        if role_of(con, team_id, user.id) != ROLE_ADMIN:
            raise HTTPException(403, "只有团队管理员可以添加成员")
        if role not in (ROLE_ADMIN, ROLE_MEMBER):
            raise HTTPException(422, "角色只能是 admin 或 member")
        if app_state().db.user(user_id) is None:
            raise HTTPException(404, "用户不存在")
        con.execute("INSERT OR REPLACE INTO team_members (team_id, user_id, role, created_at) VALUES (?,?,?,?)",
                    (team_id, user_id, role, time.time()))
        con.commit()
    finally:
        con.close()
    return {"ok": True, "team": team_id, "user": user_id, "role": role}


@router.post("/teams/{team_id}/bots/{bot_id}")
async def attach_bot(team_id: str, bot_id: str, user: User = CurrentUser):
    """把 Bot 设为团队 Bot（team Bot 与个人 Bot 互斥，靠 team_id 表达）。"""
    state = app_state()
    if state.db.bot(user.id, bot_id) is None:
        raise HTTPException(404, "Bot 不存在")
    con = _con()
    try:
        if role_of(con, team_id, user.id) != ROLE_ADMIN:
            raise HTTPException(403, "只有团队管理员可以设置团队 Bot")
        con.execute("UPDATE bots SET team_id = ? WHERE id = ? AND user_id = ?", (team_id, bot_id, user.id))
        con.commit()
    finally:
        con.close()
    return {"ok": True, "bot": bot_id, "team": team_id}


@router.post("/teams/{team_id}/allowlist")
async def set_allowlist(team_id: str, connector_slug: str, allowed: bool = True, user: User = CurrentUser):
    """团队 MCP 白名单（对齐"你团队的 MCP 设置不允许使用连接器"）。"""
    con = _con()
    try:
        if role_of(con, team_id, user.id) != ROLE_ADMIN:
            raise HTTPException(403, "只有团队管理员可以改白名单")
        if allowed:
            con.execute("INSERT OR REPLACE INTO team_mcp_allowlist (team_id, connector_slug, created_at) VALUES (?,?,?)",
                        (team_id, connector_slug, time.time()))
        else:
            con.execute("DELETE FROM team_mcp_allowlist WHERE team_id = ? AND connector_slug = ?", (team_id, connector_slug))
        con.commit()
    finally:
        con.close()
    return {"ok": True, "team": team_id, "connector": connector_slug, "allowed": allowed}


@router.get("/teams/{team_id}/allowlist")
async def get_allowlist(team_id: str, user: User = CurrentUser):
    con = _con()
    try:
        if role_of(con, team_id, user.id) is None:
            raise HTTPException(403, "不是团队成员")
        rows = [r["connector_slug"] for r in con.execute(
            "SELECT connector_slug FROM team_mcp_allowlist WHERE team_id = ?", (team_id,))]
    finally:
        con.close()
    return {"team": team_id, "allowed": rows}
