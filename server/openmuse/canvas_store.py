"""画布页面的落地存储（store / rev），供 agent 与 HTTP 共用。

对应原版 `sand-canvas://frame/store/<store>/<frame>?rev=&theme=`：
画布是「有 ID、有版本、可分享」的实体，不是一个每次现渲染的临时页面。
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

from openmuse.state import app_state

STORE_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def store_dir() -> Path:
    path = app_state().settings.data_dir / "canvas_store"
    path.mkdir(parents=True, exist_ok=True)
    return path


def valid_store_id(store_id: str) -> bool:
    return bool(store_id) and bool(STORE_ID.match(store_id))


def new_store_id() -> str:
    import secrets

    return "canvas-" + secrets.token_hex(6)


def read(store_id: str, rev: str | None = None) -> dict[str, Any] | None:
    if not valid_store_id(store_id):
        return None
    base = store_dir()
    candidates = [base / f"{store_id}.json"]
    if rev:
        candidates.insert(0, base / f"{store_id}.{rev}.json")
    for path in candidates:
        if not path.exists():
            continue
        try:
            return json.loads(path.read_text("utf-8"))
        except Exception:  # noqa: BLE001 - 坏文件按不存在处理
            continue
    return None


def write(store_id: str, user_module: str, user_id: int, rev: int | None = None) -> dict[str, Any]:
    if not valid_store_id(store_id):
        raise ValueError("Invalid store id")
    if not user_module or len(user_module) > 2_000_000:
        raise ValueError("Invalid canvas module")
    base = store_dir()
    current = base / f"{store_id}.json"
    if rev is None:
        rev = 1
        if current.exists():
            try:
                rev = int(json.loads(current.read_text("utf-8")).get("rev") or 0) + 1
            except Exception:  # noqa: BLE001
                rev = 1
    if current.exists():
        try:
            old = json.loads(current.read_text("utf-8"))
            (base / f"{store_id}.{old.get('rev')}.json").write_text(
                json.dumps(old, ensure_ascii=False), encoding="utf-8"
            )
        except Exception:  # noqa: BLE001
            pass
    payload = {"rev": rev, "userModule": user_module, "updated_at": time.time(), "user_id": user_id}
    current.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return {"store": store_id, "rev": rev}


def set_share_expiry(store_id: str, ttl_hours: float | None) -> dict[str, Any]:
    """设置分享有效期；None 表示不过期（当前 store 那一版）。"""
    if not valid_store_id(store_id):
        raise ValueError("Invalid store id")
    base = store_dir()
    current = base / f"{store_id}.json"
    if not current.exists():
        raise FileNotFoundError(store_id)
    data = json.loads(current.read_text("utf-8"))
    if ttl_hours is None:
        data.pop("expires_at", None)
    else:
        # 允许很小的值：0 表示立即过期，方便自检；下限不再强制 0.1 小时
        data["expires_at"] = time.time() + max(0.0, float(ttl_hours)) * 3600
    current.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return {"store": store_id, "expires_at": data.get("expires_at")}


def share_open(store_id: str, rev: str | None = None) -> tuple[dict[str, Any] | None, str]:
    """分享读取的统一入口：返回 (数据, 原因)。原因 = ok / missing / expired。"""
    data = read(store_id, rev)
    if data is None:
        return None, "missing"
    expires_at = data.get("expires_at")
    if isinstance(expires_at, (int, float)) and expires_at and time.time() > float(expires_at):
        return None, "expired"
    return data, "ok"


def versions(store_id: str) -> list[dict[str, Any]]:
    if not valid_store_id(store_id):
        return []
    base = store_dir()
    found: dict[int, float] = {}
    current = base / f"{store_id}.json"
    if current.exists():
        try:
            data = json.loads(current.read_text("utf-8"))
            found[int(data.get("rev") or 0)] = float(data.get("updated_at") or 0)
        except Exception:  # noqa: BLE001
            pass
    for path in base.glob(f"{store_id}.*.json"):
        match = re.fullmatch(re.escape(store_id) + r"\.(\d+)\.json", path.name)
        if not match:
            continue
        rev = int(match.group(1))
        if rev in found:
            continue
        try:
            found[rev] = float(json.loads(path.read_text("utf-8")).get("updated_at") or 0)
        except Exception:  # noqa: BLE001
            found[rev] = 0.0
    return [{"rev": rev, "updated_at": ts} for rev, ts in sorted(found.items(), reverse=True)]
