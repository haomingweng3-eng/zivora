from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import Headers
from starlette.responses import PlainTextResponse

sys.path.insert(0, str(Path(__file__).resolve().parent))

from work_agent_sdk import Device, Local, Runner  # noqa: E402

from openmuse.agent import build_agent, make_model  # noqa: E402
from openmuse.api import account, activity, chats, connectors, control, device, drafts, workspace, memory, mcp_apps, rules, skills, routines as routines_api, library, pages as pages_api, plugins, teams, templates, usage as usage_api, airline_logo  # noqa: E402
from openmuse.config import load_settings  # noqa: E402
from openmuse.db import Database  # noqa: E402
from openmuse.relay import Relay  # noqa: E402
from openmuse import routines  # noqa: E402
from openmuse.resources import OpenMuseStore  # noqa: E402
from openmuse.state import AppState, set_app_state  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("openmuse")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = load_settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    db = Database(settings.database)
    db.interrupt_running()
    state = AppState(settings=settings, db=db)
    set_app_state(state)

    model = make_model(settings)
    state.model = model
    agent = build_agent(settings, model)

    nodes: list = [Local(), *[Device(user.device, wait=20) for user in db.users()]]
    runner = Runner(agents=[agent], data_dir=str(settings.runner_dir), nodes=nodes, store=OpenMuseStore(settings, db))
    async with runner:
        state.runner = runner
        relay = Relay(state)
        state.relay = relay
        relay.start()

        # 一次性迁移：把老用户平铺的 settings 搬进 scopes.personal（幂等）
        try:
            from openmuse.scoped_settings import BUCKET, migrate_flat

            migrated = 0
            for user in db.users():
                current = user.settings or {}
                if BUCKET in current:
                    continue
                db._run("UPDATE users SET settings = ? WHERE id = ?",
                        __import__("json").dumps(migrate_flat(current), ensure_ascii=False), user.id)
                migrated += 1
            if migrated:
                logger.info("settings scoped migration: %s users", migrated)
        except Exception as error:  # noqa: BLE001 - 迁移失败不阻塞启动
            logger.warning("settings scoped migration failed: %s", error)

        async def routine_loop() -> None:
            from openmuse.api.common import open_session
            from openmuse.routine_result import settle_pending, submit_routine
            while True:
                await asyncio.sleep(20)
                try:
                    con = routines._connect(str(settings.database))
                    try:
                        await settle_pending(con, state)
                        for row in routines.due(con):
                            chat = db.chat(row["chat_id"])
                            if chat is None:
                                routines.mark_run(con, row["id"], "missing-chat")
                                continue
                            # 看网页型触发器：到点先比对，没变化就保持安静（原版规则：
                            # 「只在内容变化时唤醒」），避免每 20 秒烧一次模型。
                            try:
                                watch = (json.loads(row.get("trigger_json") or "{}") or {}).get("watch")
                            except Exception:  # noqa: BLE001
                                watch = None
                            verdict = None
                            if isinstance(watch, dict) and str(watch.get("url", "")).startswith(("http://", "https://")):
                                from openmuse.watch_tools import check_watch, describe_change
                                from openmuse.proactive import notification_due
                                owner = db.user(chat.user_id)
                                if not owner or not owner.settings.get("watch", True):
                                    routines.mark_run(con, row["id"], "disabled")
                                    continue
                                try:
                                    verdict = await check_watch(chat.id, row["id"], watch)
                                except Exception as error:
                                    routines.mark_run(con, row["id"], "watch-error: " + type(error).__name__)
                                    if not routines.get(con, row["id"])["enabled"]:
                                        db.queue_briefing("paused-" + row["id"] + str(time.time_ns()), chat.id,
                                            {"summary": f"「{row['name']}」连续三次无法读取，已暂停。请检查页面和监控条件。"},
                                            notification_due(owner.settings, time.time(), settings.timezone))
                                    continue
                                if not verdict["changed"]:
                                    routines.mark_run(con, row["id"], verdict["reason"])
                                    continue
                                if watch.get("notify_only"):
                                    summary = f"「{row['name']}」" + describe_change(watch, verdict)
                                    details = []
                                    if verdict["mode"] == "digest":
                                        details = ["之前 · " + verdict["before"], "现在 · " + verdict["excerpt"]]
                                    elif verdict["mode"] == "keyword":
                                        details = [verdict["excerpt"]]
                                    db.queue_briefing("watch-" + row["id"] + str(time.time_ns()), chat.id,
                                        {"summary": summary, "details": details,
                                         "source": {"label": "查看原网页", "url": verdict["url"]}},
                                        notification_due(owner.settings, time.time(), settings.timezone))
                                    routines.mark_run(con, row["id"], "changed", summary)
                                    continue
                            try:
                                await submit_routine(await open_session(chat), con, row, verdict)
                            except Exception as error:  # noqa: BLE001
                                # 发送即失败（模型不可用、会话不可写）算一次真实失败，
                                # 连续三次会由 mark_run 自动暂停这条例行。
                                routines.mark_run(con, row["id"], f"error: {type(error).__name__}")
                                logger.warning("routine %s send failed: %s", row["id"], error)
                    finally:
                        con.close()
                except Exception as error:  # noqa: BLE001
                    logger.warning("routine runner error: %s", error)

        task = asyncio.create_task(routine_loop())
        from openmuse import followup
        mail_task = asyncio.create_task(followup.monitor(state)) if followup.configured() else None
        logger.info(
            "OpenMuse started: model %s, %s, data directory %s",
            settings.model,
            "workspace, browser and computer on this machine" if settings.local else "workspace, browser and computer on the user's devices",
            settings.data_dir,
        )
        try:
            yield
        finally:
            task.cancel()
            if mail_task:
                mail_task.cancel()
                await asyncio.gather(mail_task, return_exceptions=True)
            await relay.stop()
            state.relay = None
    db.close()
    set_app_state(None)


app = FastAPI(title="OpenMuse", lifespan=lifespan)

class DesktopOrigin:
    """The loopback UI signs in automatically. Other web pages must not inherit that access."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        kind = scope["type"]
        if kind not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        headers = Headers(scope=scope)
        host = headers.get("host", "")
        origin = headers.get("origin")
        # A paired VM uses the host's VM address and sends no browser headers.
        native_device = (scope["path"] in ("/work_agent_sdk/nodes", "/api/device/claim")
                         and origin is None and "sec-fetch-site" not in headers)
        scheme = "https" if scope["scheme"] in ("https", "wss") else "http"
        port = scope["server"][1]
        hosts = {f"{name}:{port}" for name in ("127.0.0.1", "localhost", "[::1]")}
        if port == (443 if scheme == "https" else 80):
            hosts.update(("127.0.0.1", "localhost", "[::1]"))
        allowed = (host in hosts and (origin is None or origin == f"{scheme}://{host}")
                   and len(headers.getlist("origin")) <= 1)
        if not native_device and not allowed:
            if kind == "websocket":
                return await send({"type": "websocket.close", "code": 1008})
            return await PlainTextResponse("Use the desktop app's own address", status_code=403)(scope, receive, send)
        await self.app(scope, receive, send)


desktop = os.getenv("ZIVORA_DESKTOP") == "1"
if desktop:
    app.add_middleware(DesktopOrigin)
else:
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@app.middleware("http")
async def no_cache_markup(request, call_next):
    response = await call_next(request)
    path = request.url.path
    if path.endswith(".html") or path.endswith("/") or path.startswith("/grok"):
        response.headers["Cache-Control"] = "no-store"
        if desktop:
            response.headers["X-Frame-Options"] = "SAMEORIGIN"
    return response

for module in (account, chats, activity, device, connectors, control, drafts, workspace, memory, mcp_apps, rules, skills, routines_api, library, pages_api, plugins, teams, templates, usage_api, airline_logo):
    app.include_router(module.router)

if not desktop:
    from openmuse.api import dictation
    app.include_router(dictation.router)


@app.get("/api/health")
async def health():
    from openmuse.state import app_state

    return {"ok": True, "model": app_state().settings.model}


# Optional same-origin Web deployment: API/WebSocket routes above take precedence.
web_dir = os.environ.get("OPENMUSE_WEB_DIR")
if web_dir:
    root = Path(web_dir).expanduser().resolve()
    if not (root / "index.html").is_file():
        raise ValueError("OPENMUSE_WEB_DIR must contain a built Flutter index.html")
    app.mount("/", StaticFiles(directory=root, html=True), name="web")
