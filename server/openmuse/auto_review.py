"""自动审查（对齐原版 auto-review-approval）。

原版在审批之上有一层"自动审查"：低风险、可逆、作用域内的操作自动放行并留痕；
高风险（写外部系统、动钱、删数据）仍必须人工确认。

这里的判定是纯本地规则，不调用模型——避免"用模型审查模型"的循环成本。
"""
from __future__ import annotations

from typing import Any

# 只读、可逆、作用域内的工具：可以自动放行
AUTO_OK_PREFIXES = ("read_", "list_", "search_", "get_", "load_", "web_search", "fetch_webpage",
                    "weather_", "map_", "train_", "currency_", "show_", "find_")
# 永远人工：写外部、动钱、删除、登录
NEVER_AUTO = ("send_email", "send_mail", "send_test_email", "draft_email", "shell", "computer_",
              "browser_takeover", "computer_takeover", "delete_", "pay", "book", "order",
              "share_file", "create_calendar_event")


def review(tool: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
    """返回 {decision: auto_allow|ask, reason}。

    `auto_allow` 只代表"这一层不拦"，最终仍由 policy/审批决定；
    它的价值是把大量只读操作从"问用户"里摘出去。
    """
    name = str(tool or "")
    if not name:
        return {"decision": "ask", "reason": "无工具名"}
    if any(name.startswith(prefix) or name == prefix for prefix in NEVER_AUTO):
        return {"decision": "ask", "reason": "写外部/动钱/删除/接管类操作，必须人工确认"}
    if any(name.startswith(prefix) for prefix in AUTO_OK_PREFIXES):
        return {"decision": "auto_allow", "reason": "只读或可逆操作，自动放行并留痕"}
    return {"decision": "ask", "reason": "未知工具，按需人工确认"}
