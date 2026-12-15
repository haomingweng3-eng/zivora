from __future__ import annotations

import hashlib
import secrets
import shlex
import time
from collections import defaultdict, deque

from fastapi import APIRouter, HTTPException, Request, WebSocket
from pydantic import BaseModel, Field
from work_agent_sdk import Device

from openmuse.api.account import device_summary
from openmuse.auth import CurrentUser
from openmuse.db import User
from openmuse.nodes import device_snapshot
from openmuse.state import app_state

router = APIRouter()


def _nodes_url(request: Request) -> str:
    base = app_state().settings.public_url or str(request.base_url).rstrip("/")
    if base.startswith("https://"):
        base = "wss://" + base[len("https://") :]
    elif base.startswith("http://"):
        base = "ws://" + base[len("http://") :]
    return base.rstrip("/") + "/work_agent_sdk/nodes"


@router.websocket("/work_agent_sdk/nodes")
async def nodes(websocket: WebSocket):
    runner = app_state().runner
    assert runner is not None
    await runner.nodes.websocket(websocket)


@router.get("/api/device")
async def get_device(user: User = CurrentUser):
    from openmuse import followup
    info = {**device_summary(user), **await device_snapshot(user)}
    if info["target"] == "local":
        info["attention"] = bool(user.settings.get("attention"))
        info["mail_followup"] = followup.allowed(user)
        info["threads"] = [dict(row) for row in app_state().db._all(
            "SELECT t.chat_id,t.ref,t.goal,t.status,t.failures FROM mail_threads t JOIN chats c ON t.chat_id=c.id "
            "WHERE c.user_id=? AND t.account=? AND c.hidden=0", user.id, followup.account())] if info["mail_followup"] else []
    return info


@router.delete("/api/device/threads/{chat_id}/{ref}")
async def stop_thread(chat_id: str, ref: str, user: User = CurrentUser):
    from openmuse.api.common import own_chat
    own_chat(user, chat_id)
    app_state().db._run("DELETE FROM mail_threads WHERE chat_id=? AND ref=?", chat_id, ref)
    return {"ok":True}


CODE_TTL = 600
_claims: dict[str, deque] = defaultdict(deque)
_failures: deque = deque()


def _code_digest(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


def _limit(key: str) -> None:
    now = time.time()
    for queue, limit in ((_claims[key], 10), (_failures, 100)):
        while queue and now - queue[0] > 300:
            queue.popleft()
        if len(queue) >= limit:
            raise HTTPException(429, "Too many attempts. Try again in a few minutes.")


def _http_base(request: Request) -> str:
    return (app_state().settings.public_url or str(request.base_url)).rstrip("/")


@router.post("/api/device/code")
async def pairing_code(request: Request, user: User = CurrentUser):
    state = app_state()
    if state.settings.local:
        raise HTTPException(409, "The workspace, browser and computer run on the server; there is nothing to connect")
    code = f"{secrets.randbelow(1_000_000):06d}"
    issued_at = time.time()
    expires_at = issued_at + CODE_TTL
    state.db.set_pairing_code(user.id, _code_digest(code), expires_at)
    server = _http_base(request)
    return {
        "code": code,
        "issued_at": issued_at,
        "expires_at": expires_at,
        "server": server,
        "command": f"./examples/showcase/openmuse/device/start-device.sh --server {shlex.quote(server)} --code {code}",
    }


class ClaimIn(BaseModel):
    code: str = Field(min_length=6, max_length=12)


@router.post("/api/device/claim")
async def claim_device(body: ClaimIn, request: Request):
    source = request.client.host if request.client else "unknown"
    _limit(source)
    state = app_state()
    runner = state.runner
    assert runner is not None
    user_id = state.db.take_pairing_code(_code_digest(body.code.strip().replace(" ", "")))
    user = state.db.user(user_id) if user_id is not None else None
    if user is None:
        _claims[source].append(time.time())
        _failures.append(time.time())
        raise HTTPException(400, "This code is wrong or has expired. Get a new one in the app.")

    if user.device not in runner.nodes.names():
        runner.nodes.add(Device(user.device, wait=20))
    token = await runner.nodes.issue_token(user.device)
    state.db.set_device_paired(user.id, True)
    if state.relay is not None:
        state.relay.notify(user.id, "device")
    return {"name": user.device, "token": token, "url": _nodes_url(request), "workspace": state.settings.workspace_path}


@router.delete("/api/device")
async def unpair_device(user: User = CurrentUser):
    state = app_state()
    runner = state.runner
    assert runner is not None
    if state.settings.local:
        raise HTTPException(
            409, "The workspace, browser and computer run on the server; there is nothing to disconnect"
        )
    await runner.nodes.revoke(user.device)
    state.db.set_device_paired(user.id, False)
    if state.relay is not None:
        state.relay.notify(user.id, "device")
    return {"ok": True}


@router.get("/computer/state")
async def computer_state(user: User = CurrentUser):
    """工作电脑的四态（对齐原版文案）：ready / unavailable / closed / suspended。

    - ready：设备在线且允许工作
    - unavailable：有设备但连接不上（`Bot 的电脑视图不可用`）
    - closed：用户关掉了电脑能力（`Bot 的电脑视图已关闭`）
    - suspended：空闲休眠（`Bot 的电脑休眠时已暂停`）
    """
    settings = user.settings or {}
    from openmuse.scoped_settings import PERSONAL, scoped

    enabled = scoped(settings, PERSONAL, "computer", True)
    if not enabled:
        return {"state": "closed", "label": "Bot 的电脑视图已关闭"}
    snapshot = await device_snapshot(user)
    if snapshot["connection"] == "paused" or scoped(settings, PERSONAL, "computer_suspended", False):
        return {"state": "suspended", "label": "工作电脑已暂停"}
    if not snapshot["online"]:
        return {"state": "unavailable", "label": "工作电脑尚未配对" if snapshot["connection"] == "unpaired" else "工作电脑离线"}
    if not (snapshot["capabilities"]["browser"] or snapshot["capabilities"]["screen"]):
        return {"state": "unavailable", "label": "工作电脑在线，画面不可用"}
    if not snapshot["capabilities"]["screen"]:
        return {"state": "ready", "label": "浏览器已连接，系统桌面操作不可用"}
    return {"state": "ready", "label": "Bot 的电脑已连接"}
