"""Live exchange rates for travel/budget answers (no key required)."""
from __future__ import annotations

from typing import Annotated

import httpx
from pydantic import Field
from work_agent_sdk import ToolError, tool

LATEST = "https://open.er-api.com/v6/latest/"


@tool(
    description=(
        "Look up the live exchange rate between two currencies, e.g. CNY to USD. "
        "Use it for travel budgets and price comparisons instead of guessing."
    ),
)
async def currency_rate(
    ctx,
    base: Annotated[str, Field(description="Base currency code, e.g. CNY")],
    target: Annotated[str, Field(description="Target currency code, e.g. USD")],
) -> str:
    base, target = base.strip().upper(), target.strip().upper()
    try:
        async with httpx.AsyncClient(timeout=15, trust_env=False) as client:
            response = await client.get(LATEST + base)
            response.raise_for_status()
            data = response.json()
    except httpx.HTTPError as exc:
        raise ToolError(f"汇率服务暂时不可用：{exc}", code="rate_unavailable") from None
    rates = data.get("rates") or {}
    if target not in rates:
        raise ToolError(f"不支持的货币：{target}", code="bad_currency")
    rate = rates[target]
    stamp = data.get("time_last_update_utc", "")
    return f"1 {base} = {rate:g} {target}" + (f"（更新于 {stamp}）" if stamp else "")
