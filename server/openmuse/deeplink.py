"""深链解析（对齐原版 grokbot:// scheme）。

原版两类：
  grokbot://app/v1/prompt?id=<bot-id>&text=<message>   ≤1000 字，仅填入输入框，不发送
  grokbot://app/v1/plugin/add?id=<plugin-slug>
新的 safe scheme 也接受（orca:// 等价）。
"""
from __future__ import annotations

from urllib.parse import parse_qs, urlparse

MAX_TEXT = 1000
SCHEMES = ("grokbot:", "orca:")


def parse(url: str) -> dict:
    raw = (url or "").strip()
    if not raw:
        return {"ok": False, "error": "empty"}
    try:
        parsed = urlparse(raw)
    except ValueError as error:
        return {"ok": False, "error": f"invalid url: {error}"}
    if parsed.scheme not in [s.rstrip(":") for s in SCHEMES]:
        return {"ok": False, "error": f"unsupported scheme: {parsed.scheme}"}
    # grokbot://app/v1/prompt → netloc="app"，path="/v1/prompt"，要拼起来看
    host = (parsed.netloc or "").strip("/")
    tail = (parsed.path or "").lstrip("/")
    path = "/".join(x for x in (host, tail) if x)
    query = parse_qs(parsed.query)
    if path == "app/v1/prompt":
        bot_id = (query.get("id") or [""])[0]
        text = (query.get("text") or [""])[0]
        if not bot_id:
            return {"ok": False, "error": "missing id"}
        # 只填入不发送；超长直接截断，与原版一致的 1000 字上限
        return {"ok": True, "action": "prefill", "bot_id": bot_id,
                "text": text[:MAX_TEXT], "truncated": len(text) > MAX_TEXT}
    if path == "app/v1/plugin/add":
        slug = (query.get("id") or [""])[0]
        if not slug:
            return {"ok": False, "error": "missing id"}
        return {"ok": True, "action": "plugin_add", "slug": slug}
    return {"ok": False, "error": f"unknown path: {path}"}
