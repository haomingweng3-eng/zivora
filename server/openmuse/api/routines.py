"""例行任务（Routine）API：列表 / 暂停 / 恢复 / 删除。"""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from openmuse import routines
from openmuse.auth import CurrentUser
from openmuse.db import User
from openmuse.state import app_state

router = APIRouter(prefix="/api")


def _con() -> sqlite3.Connection:
    return routines._connect(str(app_state().settings.database))


class RoutinePatch(BaseModel):
    enabled: bool | None = None
    name: str | None = None
    prompt: str | None = None
    schedule: str | None = None


@router.get("/routines")
async def list_routines(user: User = CurrentUser):
    con = _con()
    try:
        rows = [dict(row) for row in con.execute("SELECT * FROM routines WHERE user_id = ? ORDER BY created_at", (user.id,))]
    finally:
        con.close()
    # 把看网页型触发器翻译成一句人话，前端/用户能直接看出"这条例行在等什么条件"。
    import json as _json

    for row in rows:
        row["watch"] = None
        raw = row.get("trigger_json") or ""
        if not raw:
            continue
        try:
            watch = (_json.loads(raw) or {}).get("watch")
        except Exception:  # noqa: BLE001
            continue
        if not isinstance(watch, dict):
            continue
        mode = str(watch.get("mode") or "digest")
        url = str(watch.get("url") or "")
        if mode == "numeric":
            row["watch"] = f"{url} · 数值 {watch.get('number')} · {'高于' if watch.get('above', True) else '低于'}才唤醒"
        elif mode == "keyword":
            row["watch"] = f"{url} · 出现「{watch.get('keyword') or ''}」才唤醒"
        else:
            row["watch"] = f"{url} · 内容有变化才唤醒"
    return {"routines": rows}


@router.get("/routines/{routine_id}/runs")
async def routine_runs(routine_id: str, user: User = CurrentUser):
    con = _con()
    try:
        row = routines.get(con, routine_id)
        if not row or row["user_id"] != user.id:
            raise HTTPException(404, "Routine not found")
        items = routines.runs(con, routine_id)
    finally:
        con.close()
    return {"runs": items}


@router.patch("/routines/{routine_id}")
async def patch_routine(routine_id: str, body: RoutinePatch, user: User = CurrentUser):
    con = _con()
    try:
        row = routines.get(con, routine_id)
        if not row or row["user_id"] != user.id:
            raise HTTPException(404, "Routine not found")
        if body.enabled is not None:
            row = routines.set_enabled(con, routine_id, body.enabled)
        if any(value is not None for value in (body.name, body.prompt, body.schedule)):
            row = routines.update(con, routine_id, name=body.name, prompt=body.prompt, schedule=body.schedule)
    finally:
        con.close()
    return {"routine": row}


@router.delete("/routines/{routine_id}")
async def delete_routine(routine_id: str, user: User = CurrentUser):
    con = _con()
    try:
        row = routines.get(con, routine_id)
        if not row or row["user_id"] != user.id:
            raise HTTPException(404, "Routine not found")
        routines.delete(con, routine_id)
    finally:
        con.close()
    return {"ok": True}
