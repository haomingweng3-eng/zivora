"""例行任务执行结果的观察与回写。

单独成模块，便于脱离服务生命周期测试：给它一个 session 和数据库路径，
它订阅事件，把结局写回 routine_runs（completed / error）。
"""
from __future__ import annotations

import asyncio
import logging

logger = logging.getLogger("openmuse")

# TurnStatus 的合法值是 completed/waiting/stopped/error/rejected/cancelled——
# 没有 "failed"。rejected 表示被策略拒绝，cancelled 通常是用户主动停，不算失败。
FAILED_STATUSES = ("error", "rejected")


async def watch_result(session, db_path: str, routine_id: str, timeout: float = 600) -> str | None:
    """等这一轮结束，把结局写回 routine_runs。返回写下的状态（测试用）。"""
    from work_agent_sdk.events import MessageCompleted, TurnEnded  # type: ignore

    from openmuse import routines

    def record(status: str) -> None:
        con = routines._connect(db_path)
        try:
            routines.mark_run(con, routine_id, status)
        finally:
            con.close()

    try:
        async with asyncio.timeout(timeout):
            async for event in session.events(children=True):
                if isinstance(event, TurnEnded):
                    result = getattr(event, "result", None)
                    status = str(getattr(result, "status", "") or "")
                    if status in FAILED_STATUSES:
                        error = getattr(result, "error", None)
                        code = getattr(error, "code", "") or status
                        record(f"error: {code}"[:180])
                        return f"error: {code}"
                    continue
                if isinstance(event, MessageCompleted):
                    message = getattr(event, "message", None)
                    if getattr(message, "role", "") == "assistant":
                        record("completed")
                        return "completed"
    except (TimeoutError, asyncio.TimeoutError):
        return None
    except Exception as error:  # noqa: BLE001 - 观察失败不影响例行本身
        logger.warning("routine %s result watch ended: %s", routine_id, error)
        return None
    return None
