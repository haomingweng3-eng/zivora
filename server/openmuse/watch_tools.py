"""Read-only page watcher: compare a page's text with the last snapshot and report only real changes."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Annotated, Any

import asyncio
import math
from openmuse.web_search_tools import _read_public
from pydantic import Field
from work_agent_sdk import ToolError, tool

from openmuse.state import app_state

_TAGS = re.compile(r"<script.*?</script>|<style.*?</style>|<[^>]+>", re.S | re.I)


def _snapshot_dir() -> Path:
    root = app_state().settings.data_dir / "watch"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _text_of(html: str) -> str:
    text = _TAGS.sub(" ", html)
    return " ".join(text.split())


@tool(parallel=True,
    description=(
        "Read a public page and compare it with the previous snapshot for this URL. "
        "Returns changed=false when nothing meaningful changed; changed=true with a short excerpt otherwise. "
        "Use it for scheduled checks instead of re-reading the whole page."
    ),
)
async def watch_page(
    ctx,
    url: Annotated[str, Field(description="Public http(s) URL to watch")],
    limit: Annotated[int, Field(description="Max characters of the excerpt when changed", ge=80, le=2000)] = 400,
    mode: Annotated[
        str,
        Field(description="Wake condition: digest (any change), keyword (new term appears), numeric (value crosses threshold)"),
    ] = "digest",
    keyword: Annotated[str, Field(description="For mode=keyword: the term to wait for")] = "",
    number: Annotated[float | None, Field(description="For mode=numeric: threshold to compare against")] = None,
    above: Annotated[bool, Field(description="For mode=numeric: True fires when value > threshold, False when value < threshold")] = True,
    number_pattern: Annotated[str, Field(description="For mode=numeric: regex locating the number to compare, e.g. 票价￥(\\d+)")] = "",
) -> str:
    config = dict(url=url, mode=mode, keyword=keyword, number=number, above=above, number_pattern=number_pattern)
    return json.dumps(await check_watch(ctx.root_id, "manual", config, limit), ensure_ascii=False)


async def check_watch(chat_id, routine_id, watch, limit=400):
    url = watch["url"].strip()
    mode = watch.get("mode") or "digest"
    term = (watch.get("keyword") or "").strip()
    threshold = watch.get("number")
    above = watch.get("above", True)
    pattern = watch.get("number_pattern") or r"-?\d+(?:\.\d+)?"
    if mode not in ("digest", "numeric", "keyword") or (mode == "keyword" and not term):
        raise ToolError("请指定监控方式和关键词。", code="invalid_watch")
    if mode == "numeric" and (not isinstance(threshold, (int, float)) or not math.isfinite(threshold)):
        raise ToolError("请指定数值阈值。", code="invalid_watch")
    identity = [chat_id, routine_id, url, mode, term, threshold, above, pattern]
    key = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
    path = _snapshot_dir() / f"{key}.json"
    _, raw, charset = await asyncio.to_thread(_read_public, url)
    if len(raw) > 512 * 1024:
        raise ToolError("页面过大，无法完整比对。", code="large_page")
    text = _text_of(raw.decode(charset, errors="replace"))
    if not text:
        raise ToolError("没有可读正文，保留上次记录。", code="empty_page")
    previous = json.loads(path.read_text()) if path.exists() else None
    old = previous["text"] if previous else ""
    value = None
    hit = False
    if mode == "numeric":
        match = re.search(pattern, text)
        if not match:
            raise ToolError("找不到监控数值，保留上次记录。", code="missing_value")
        value = float(match.group(1) if match.groups() else match.group())
        hit = value > threshold if above else value < threshold
    elif mode == "keyword":
        hit = term.casefold() in text.casefold()
    changed = previous is not None and (old != text if mode == "digest" else hit and not previous["hit"])
    reason = ("baseline" if previous is None else "unchanged" if not changed else
              {"numeric":"threshold_crossed", "keyword":"keyword_seen", "digest":"digest_changed"}[mode])
    if previous is None or old != text:
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(dict(text=text, value=value, hit=hit), ensure_ascii=False))
        temp.replace(path)
    index = next((i for i, (a,b) in enumerate(zip(old, text)) if a != b), min(len(old),len(text)))
    if mode == "keyword" and hit:
        index = text.casefold().find(term.casefold())
    start = max(0, index - min(60,limit//3))
    return dict(ok=True, url=url, mode=mode, changed=changed, reason=reason,
                value=value, previous_value=previous["value"] if previous else None,
                first_seen=previous is None, text_length=len(text),
                before=old[start:start+limit] if changed else "",
                excerpt=text[start:start+limit] if changed else "")


def describe_change(watch, verdict):
    if verdict["mode"] == "numeric":
        direction = "高于" if watch.get("above", True) else "低于"
        return f"{verdict['previous_value']:g} → {verdict['value']:g}，现已{direction} {watch['number']:g}。"
    if verdict["mode"] == "keyword":
        return f"页面新出现了「{watch['keyword']}」。"
    return "页面内容已有更新。"
