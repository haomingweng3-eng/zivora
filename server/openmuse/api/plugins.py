"""插件（plugin）最小实现。

对齐原版的四组能力：安装/鉴权、发布/下架、数据与外观、技能联动。
本轮只做「安装 + 发布/下架」闭环，其余留给后续：
- 配置共享、凭据私有（plugin_accounts）暂未建表，凭据仍走连接器；
- 团队 MCP 白名单未接（需要 team 模型）。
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

SCHEMA = """
CREATE TABLE IF NOT EXISTS plugins (
    id TEXT PRIMARY KEY,
    slug TEXT NOT NULL,
    name TEXT NOT NULL,
    publisher_user_id INTEGER NOT NULL,
    published INTEGER NOT NULL DEFAULT 0,
    manifest TEXT NOT NULL DEFAULT '{}',
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS plugin_installs (
    bot_id TEXT NOT NULL,
    plugin_id TEXT NOT NULL,
    config TEXT NOT NULL DEFAULT '{}',
    created_at REAL NOT NULL,
    PRIMARY KEY (bot_id, plugin_id)
);
CREATE TABLE IF NOT EXISTS plugin_accounts (
    user_id INTEGER NOT NULL,
    plugin_id TEXT NOT NULL,
    credential_ref TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL,
    PRIMARY KEY (user_id, plugin_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS plugins_slug ON plugins(slug);
"""


def _con():
    from openmuse import routines

    con = routines._connect(str(app_state().settings.database))
    con.executescript(SCHEMA)
    return con


def _row(row) -> dict[str, Any]:
    data = dict(row)
    try:
        data["manifest"] = json.loads(data.get("manifest") or "{}")
    except Exception:  # noqa: BLE001
        data["manifest"] = {}
    data["published"] = bool(data.get("published"))
    return data


class PluginIn(BaseModel):
    slug: str = Field(min_length=2, max_length=60)
    name: str = Field(min_length=1, max_length=80)
    manifest: dict[str, Any] = Field(default_factory=dict)


@router.get("/plugins")
async def list_plugins(user: User = CurrentUser):
    con = _con()
    try:
        rows = [dict(r) for r in con.execute(
            "SELECT * FROM plugins WHERE published = 1 OR publisher_user_id = ? ORDER BY created_at DESC", (user.id,))]
        mine = [dict(r) for r in con.execute(
            "SELECT plugin_id, bot_id FROM plugin_installs")]
    finally:
        con.close()
    return {"plugins": [_row(r) for r in rows], "installs": mine}


@router.post("/plugins")
async def create_plugin(body: PluginIn, user: User = CurrentUser):
    con = _con()
    now = time.time()
    pid = "plg_" + secrets.token_hex(8)
    try:
        exists = con.execute("SELECT id FROM plugins WHERE slug = ?", (body.slug,)).fetchone()
        if exists is not None:
            raise HTTPException(409, "这个 slug 已被占用")
        con.execute(
            "INSERT INTO plugins (id, slug, name, publisher_user_id, published, manifest, created_at) VALUES (?,?,?,?,0,?,?)",
            (pid, body.slug, body.name, user.id, json.dumps(body.manifest, ensure_ascii=False), now),
        )
        con.commit()
    finally:
        con.close()
    return {"id": pid, "slug": body.slug, "published": False}


@router.post("/plugins/{plugin_id}/publish")
async def publish_plugin(plugin_id: str, published: bool = True, user: User = CurrentUser):
    con = _con()
    try:
        row = con.execute("SELECT publisher_user_id FROM plugins WHERE id = ?", (plugin_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "插件不存在")
        if int(row["publisher_user_id"]) != int(user.id):
            raise HTTPException(403, "只有发布者可以上下架")
        con.execute("UPDATE plugins SET published = ? WHERE id = ?", (1 if published else 0, plugin_id))
        con.commit()
    finally:
        con.close()
    return {"id": plugin_id, "published": published}


@router.post("/plugins/{plugin_id}/install")
async def install_plugin(plugin_id: str, bot_id: str, user: User = CurrentUser):
    """安装到某个 Bot。配置共享、凭据各人自理（凭据仍走连接器，不进这里）。"""
    state = app_state()
    if state.db.bot(user.id, bot_id) is None:
        raise HTTPException(404, "Bot 不存在")
    con = _con()
    try:
        row = con.execute("SELECT published, publisher_user_id FROM plugins WHERE id = ?", (plugin_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "插件不存在")
        if not row["published"] and int(row["publisher_user_id"]) != int(user.id):
            raise HTTPException(403, "未发布的插件只有发布者能装")
        # 团队 MCP 白名单：Bot 属于某团队时，插件声明的连接器必须在白名单里
        bot_row = con.execute("SELECT team_id FROM bots WHERE id = ?", (bot_id,)).fetchone()
        team_id = bot_row["team_id"] if bot_row and "team_id" in bot_row.keys() else None
        if team_id:
            manifest_row = con.execute("SELECT manifest FROM plugins WHERE id = ?", (plugin_id,)).fetchone()
            try:
                manifest = json.loads(manifest_row["manifest"] or "{}") if manifest_row else {}
            except Exception:  # noqa: BLE001
                manifest = {}
            needed = [str(x) for x in (manifest.get("connectors") or [])]
            if needed:
                allowed = {r["connector_slug"] for r in con.execute(
                    "SELECT connector_slug FROM team_mcp_allowlist WHERE team_id = ?", (team_id,))}
                blocked = [c for c in needed if c not in allowed]
                if blocked:
                    raise HTTPException(403, f"团队 MCP 设置不允许使用：{', '.join(blocked)}")
        con.execute(
            "INSERT OR REPLACE INTO plugin_installs (bot_id, plugin_id, config, created_at) VALUES (?,?,?,?)",
            (bot_id, plugin_id, "{}", time.time()),
        )
        con.commit()
    finally:
        con.close()
    return {"ok": True, "plugin": plugin_id, "bot": bot_id}


class AccountIn(BaseModel):
    credential_ref: str = Field(default="", max_length=200)


@router.post("/plugins/{plugin_id}/account")
async def connect_account(plugin_id: str, body: AccountIn, user: User = CurrentUser):
    """每人自己的插件账号（对齐"设置共享、凭据不共享"）。

    只存引用（credential_ref），不存明文；真正的密钥仍在连接器/Vault 里。
    """
    con = _con()
    try:
        if con.execute("SELECT id FROM plugins WHERE id = ?", (plugin_id,)).fetchone() is None:
            raise HTTPException(404, "插件不存在")
        con.execute(
            "INSERT OR REPLACE INTO plugin_accounts (user_id, plugin_id, credential_ref, created_at) VALUES (?,?,?,?)",
            (user.id, plugin_id, body.credential_ref, time.time()),
        )
        con.commit()
    finally:
        con.close()
    return {"ok": True, "plugin": plugin_id, "has_credential": bool(body.credential_ref)}


@router.get("/plugins/{plugin_id}/account")
async def account_state(plugin_id: str, user: User = CurrentUser):
    con = _con()
    try:
        row = con.execute("SELECT credential_ref FROM plugin_accounts WHERE user_id = ? AND plugin_id = ?",
                          (user.id, plugin_id)).fetchone()
    finally:
        con.close()
    return {"plugin": plugin_id, "connected": bool(row and row["credential_ref"]),
            "credential_ref": (row["credential_ref"] if row else "")}
