"""用量（按 Bot 拆分）。

原版有「Grok Bot 的使用量」「使用量的内幕（按 Bot 拆分）」。
我们现有的可统计口径：model_budget 的 steps（每次 turn 的步数）+ 会话数 + 产物数。
真实 token 用量在 SDK 的 turn.result.usage 里，尚未落库——这里先给"可统计的部分"。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from openmuse.auth import CurrentUser
from openmuse.db import User
from openmuse.state import app_state

router = APIRouter(prefix="/api")


@router.get("/usage")
async def usage(user: User = CurrentUser):
    state = app_state()
    db = state.db
    chats = db.chats(user.id)
    by_bot: dict[str, dict[str, Any]] = {}
    for chat in chats:
        bot_id = chat.bot_id or "unassigned"
        row = db.bot(user.id, bot_id) if bot_id != "unassigned" else None
        entry = by_bot.setdefault(bot_id, {
            "bot_id": bot_id,
            "name": (row["name"] if row else "未分配"),
            "chats": 0,
            "steps": 0,
            "artifacts": 0,
        })
        entry["chats"] += 1
    rows = db._all(
        "SELECT root_id, SUM(steps) AS steps FROM model_budget WHERE root_id IN "
        f"({','.join('?' * len(chats)) or 'NULL'}) GROUP BY root_id", *[c.id for c in chats]
    ) if chats else []
    chat_bot = {c.id: (c.bot_id or "unassigned") for c in chats}
    for row in rows:
        bot_id = chat_bot.get(row["root_id"])
        if bot_id in by_bot:
            by_bot[bot_id]["steps"] += int(row["steps"] or 0)
    for chat in chats:
        bot_id = chat.bot_id or "unassigned"
        if bot_id not in by_bot:
            continue
        uploads = db.uploads_of_chat(chat.id)
        by_bot[bot_id]["artifacts"] += len([u for u in uploads if u["from_agent"]])
    # 真实 token 用量（token_usage 表）
    usage_rows = db._all(
        "SELECT root_id, SUM(input_tokens) i, SUM(output_tokens) o, SUM(cache_read_tokens) cr,"
        " SUM(cache_write_tokens) cw, SUM(reasoning_tokens) rt FROM token_usage WHERE root_id IN "
        f"({','.join('?' * len(chats)) or 'NULL'}) GROUP BY root_id", *[c.id for c in chats]
    ) if chats else []
    for row in usage_rows:
        bot_id = chat_bot.get(row["root_id"])
        entry = by_bot.get(bot_id)
        if entry is None:
            continue
        entry["input_tokens"] = entry.get("input_tokens", 0) + int(row["i"] or 0)
        entry["output_tokens"] = entry.get("output_tokens", 0) + int(row["o"] or 0)
        entry["reasoning_tokens"] = entry.get("reasoning_tokens", 0) + int(row["rt"] or 0)
    for entry in by_bot.values():
        entry.setdefault("input_tokens", 0)
        entry.setdefault("output_tokens", 0)
        entry.setdefault("reasoning_tokens", 0)
    items = sorted(by_bot.values(), key=lambda x: (-x["steps"], -x["chats"]))
    totals = {
        "chats": sum(item["chats"] for item in items),
        "steps": sum(item["steps"] for item in items),
        "artifacts": sum(item["artifacts"] for item in items),
        "input_tokens": sum(item["input_tokens"] for item in items),
        "output_tokens": sum(item["output_tokens"] for item in items),
        "reasoning_tokens": sum(item["reasoning_tokens"] for item in items),
    }
    return {"by_bot": items, "totals": totals, "note": "token 用量来自 turn 结束时的 result.usage"}
