from __future__ import annotations

import json
import re
from collections.abc import Callable
from typing import Any

from work_agent_sdk import PendingRequest
from work_agent_sdk.core.messages import MediaPart, TextPart, ThinkingPart
from openmuse import cards
from work_agent_sdk.events import (
    MessageCompleted,
    MessageStarted,
    MessageUpdated,
    QueueChanged,
    RequestClosed,
    RequestOpened,
    SessionRewound,
    TurnEnded,
    TurnStarted,
)


UPLOAD_PATH = re.compile(r"(?:^|/)uploads/(up_[0-9a-f]+)")
NOTE_PREFIX = "\u2063[openmuse] "
FILES_PREFIX = "\u2063[openmuse-files] "


def strip_notes(text: str) -> str:
    for prefix in (NOTE_PREFIX, FILES_PREFIX):
        index = text.find(prefix)
        if index >= 0:
            text = text[:index]
    return text.rstrip()


_LINK = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_STRONG = re.compile(r"(\*\*|__)(.+?)\1")
_CODE = re.compile(r"`([^`]+)`")
_HEAD = re.compile(r"^\s{0,3}#{1,6}\s*", re.M)


def plain(text: str) -> str:
    """Strip the most common Markdown markers so list previews read like a person wrote them."""
    text = _LINK.sub(r"\1", text)
    text = _STRONG.sub(r"\2", text)
    text = _CODE.sub(r"\1", text)
    text = _HEAD.sub("", text)
    return text.replace("*", "")


QUIET = "[quiet]"
_DSML = re.compile(r"(?:<[｜|].{0,24}(?:DSML|calls)|<function_calls>|<invoke\s+name=).*", re.S | re.I)


def strip_dsml(text: str) -> str:
    """Some models emit tool-call markup as plain text; never show it to people."""
    return _DSML.sub("", text).strip()


_PASS_ONLY = re.compile(r"^\s*pass\s*[.。!！]?\s*$", re.IGNORECASE)


def is_quiet(text: str) -> bool:
    """群聊里成员"这轮没什么要说"时只回 PASS；把它和 [quiet] 一样当作静默，
    否则 PASS 会被当成正常回复推给用户。"""
    if text.lstrip().lower().startswith(QUIET):
        return True
    return bool(_PASS_ONLY.match(text or ""))


def strip_quiet(text: str) -> str:
    if is_quiet(text):
        return ""
    return text


MAX_OUTPUT = 1500
MAX_DATA = 4000

PREVIEW_FIELDS = (
    "title",
    "url",
    "command",
    "query",
    "question",
    "app",
    "path",
    "prompt",
    "name",
    "reason",
    "text",
)


def preview_args(name: str, args: dict[str, Any]) -> str:
    if name in ("browser_type", "computer_type") and isinstance(args.get("text"), str):
        return f"“{args['text'][:40]}”"
    for field in PREVIEW_FIELDS:
        value = args.get(field)
        if isinstance(value, str) and value.strip():
            return value.strip().splitlines()[0][:120]
    if isinstance(args.get("coordinate"), list):
        return "at " + ", ".join(str(int(v)) for v in args["coordinate"][:2])
    return ""


def _clip(value: Any, limit: int = MAX_DATA) -> Any:
    try:
        text = json.dumps(value, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        return None
    if len(text) <= limit:
        return json.loads(text)
    return {"truncated": text[:limit]}


def activity_label(name: str, args: dict[str, Any]) -> str:
    """Only display task metadata. Never use raw tool previews for status."""
    def field(key: str) -> str:
        return " ".join(str(args.get(key) or "").split())[:24]

    if name == "set_status":
        return " ".join(str(args.get("text") or "").split())[:60]
    if name == "export_calendar_file":
        action = "更新" if args.get("revises") else "生成"
        title = field("title")
        return f"正在{action}「{title}」的 ICS 文件" if title else f"正在{action} ICS 文件"
    if name in ("search_flights", "search_trains", "train_price_live"):
        origin = field("origin") or field("from_station")
        destination = field("destination") or field("to_station")
        route = f"{origin}到{destination}" if origin and destination else ""
        kind = "航班" if name == "search_flights" else "车次"
        return f'正在查{route}{"往返" if args.get("return_date") else ""}{kind}'
    if name == "weather_report":
        day = {"0": "今天", "1": "明天", "2": "后天"}.get(str(args.get("day_offset", 0)), "")
        return f'正在查{field("city")}{day}的天气'
    if name == "agent" and args.get("agent") == "workspace_worker":
        return "正在工作电脑上处理任务"
    return {"draft_email": "正在起草邮件", "revise_email": "正在修改邮件草稿",
            "recall_past": "正在查找之前的对话"}.get(name, "")


def _draft_data(row: dict | None) -> dict | None:
    """Only a saved draft gets the separate 20,000-character body allowance."""
    if not row or row.get("status") not in ("editable", "discarded", "sent"):
        return None
    draft = row.get("draft")
    if not isinstance(draft, dict):
        return None
    body = draft.get("body")
    if not isinstance(body, str) or not 0 < len(body) <= 20_000:
        return None

    def fields(value, keys):
        return {k: value[k] for k in keys if k in value} if isinstance(value, dict) else None

    data = {
        "draft": fields(draft, ("from", "to", "cc", "bcc", "subject")),
        "groupId": row.get("group_id"), "status": row["status"],
        "route": fields(row.get("route"), ("platform", "providerIdentifier", "sendingAddress", "senderSource")),
        "verified": fields(row.get("verified"), ("platform", "sendingAddress", "senderSource")),
    }
    if row["status"] == "editable" and (data["route"] or {}).get("senderSource") == "local_test_mailbox":
        data["environment"] = "本机 Mailpit 测试邮箱"
    if row["status"] == "sent" and row.get("result"):
        data["result"] = fields(row["result"], (
            "message_id", "mailpit_id", "recipient", "subject", "verified_readback", "internet_email_sent",
        ))
    # Keep the normal limit for metadata. Never present a partial recipient list.
    card = _clip(data)
    if not card or not card.get("draft"):
        return None
    card["draft"]["body"] = body
    return card


class Converter:
    def __init__(self, *, draft_for: Callable[[str], dict | None] | None = None) -> None:
        self.draft_for = draft_for
        self.draft_ids: set[str] = set()
        self.calls: dict[str, dict[str, str]] = {}
        self.scheduled_turns: set[str] = set()
        self.hidden_messages: set[str] = set()

    def message(self, message: Any) -> dict[str, Any] | None:
        base = {
            "id": message.id,
            "role": message.role,
            "status": message.status,
            "created_at": message.created_at,
            "turn_id": message.turn_id,
        }
        role = message.role
        if role == "user":
            images = []
            files: list[dict[str, Any]] = []
            for part in message.content:
                if isinstance(part, MediaPart) and part.kind == "image":
                    match = UPLOAD_PATH.search(part.path or "")
                    images.append({"id": match.group(1) if match else None, "mime": part.mime})
                elif isinstance(part, TextPart) and part.text.startswith(FILES_PREFIX):
                    try:
                        files = json.loads(part.text[len(FILES_PREFIX) :])
                    except ValueError:
                        files = []
            return {**base, "text": message.text, "images": images, "files": files}

        if role == "assistant":
            if message.turn_id in self.scheduled_turns:
                self.hidden_messages.add(message.id)
                return None
            calls = []
            for call in message.tool_calls:
                preview = preview_args(call.name, call.args)
                self.calls[call.id] = {"name": call.name, "preview": preview}
                label = activity_label(call.name, call.args)
                if label:
                    self.calls[call.id]["activity"] = label
                calls.append({"id": call.id, **self.calls[call.id]})
            thinking = any(isinstance(part, ThinkingPart) for part in message.content)
            return {
                **base,
                "text": strip_dsml(strip_quiet(message.text)),
                "tool_calls": calls,
                "thinking": thinking,
                "error": message.error,
                "stop_reason": message.stop_reason,
            }

        if role == "tool":
            output = message.text
            return {
                **base,
                "tool": message.tool_name,
                "call_id": message.tool_call_id,
                "preview": self.calls.get(message.tool_call_id, {}).get("preview", ""),
                "output": output[:MAX_OUTPUT] + ("…" if len(output) > MAX_OUTPUT else ""),
                "has_image": any(isinstance(part, MediaPart) for part in message.content),
                "error": message.error,
                "error_code": message.error_code,
            }

        if role == "custom":
            if message.kind == "openmuse.email_draft":
                # A replayed old event must not re-enable an already closed card.
                data = (_draft_data(self.draft_for(message.id))
                        if self.draft_for and message.display and message.id not in self.hidden_messages else None)
                if data is None:
                    self.hidden_messages.add(message.id)
                    return None
                self.draft_ids.add(message.id)
                return {**base, "kind": message.kind, "data": data, "text": ""}
            if not message.display:
                return None
            if message.kind == "openmuse.room_prompt":
                return {**base, "role": "user", "text": message.data["text"], "room_prompt": True}
            if message.kind == "openmuse.acknowledgement":
                return {**base, "role": "assistant", "text": message.data["text"]}
            if message.kind == "openmuse.coordinator_report":
                from openmuse.proactive import render_briefing

                return {**base, "role": "assistant", "text": render_briefing(message.data), "files": message.data.get("files", []),
                        "proactive": True, "job_id": message.data.get("job_id"), "author": message.data.get("bot") or "专职助手"}
            data = message.data if isinstance(message.data, dict) else {}
            value = data.get("card") if isinstance(data.get("card"), dict) else (
                data if message.kind == cards.CARD_KIND else None)
            if value is not None:
                return {**base, "kind": message.kind, "data": _clip(data), "card": _clip(value),
                        "text": message.for_model or str(value.get("summary", ""))}
            limit = 200000 if message.kind == "openmuse.richcard" else MAX_DATA
            return {**base, "kind": message.kind, "data": _clip(message.data, limit), "text": message.for_model or ""}

        return None

    def events(self, event: Any) -> list[dict[str, Any]]:
        if isinstance(event, (MessageStarted, MessageCompleted)):
            item = self.message(event.message)
            return [{"type": "message", "message": item}] if item else []

        if isinstance(event, MessageUpdated):
            if event.message_id in self.hidden_messages:
                return []
            if event.message_id.startswith("draft_") and event.message is None and event.message_id not in self.draft_ids:
                # A cursor can start on an update without a visible source card.
                return []
            if event.message is not None:
                item = self.message(event.message)
                return [{"type": "message", "message": item}] if item else []
            if event.delta:
                kind = event.delta.get("kind")
                if kind == "text":
                    return [{"type": "delta", "id": event.message_id, "text": event.delta.get("text", "")}]
                if kind == "thinking":
                    return [{"type": "thinking", "id": event.message_id}]
                if "progress" in event.delta:
                    return [{"type": "progress", "id": event.message_id, "data": _clip(event.delta["progress"], 500)}]
                return []
            if event.changes:
                changes = {key: value for key, value in event.changes.items() if key in ("status", "display")}
                if event.message_id in self.draft_ids and self.draft_for:
                    row = self.draft_for(event.message_id) if changes.get("display", True) else None
                    data = _draft_data(row)
                    if data is None:
                        self.hidden_messages.add(event.message_id)
                        changes.update(display=False, data={})
                    else:
                        changes["data"] = data
                elif "data" in event.changes:
                    changes["data"] = _clip(event.changes["data"])
                return [{"type": "patch", "id": event.message_id, "changes": changes}]
            return []

        if isinstance(event, RequestOpened):
            return [{"type": "request", "request": request(event.request)}]

        if isinstance(event, RequestClosed):
            return [
                {
                    "type": "request_closed",
                    "id": event.request_id,
                    "status": event.status,
                    "answer": _clip(event.answer, 1000),
                }
            ]

        if isinstance(event, TurnStarted):
            if event.source == "schedule" and event.turn_id:
                self.scheduled_turns.add(event.turn_id)
            return [{"type": "turn", "state": "running", "turn_id": event.turn_id, "source": event.source}]

        if isinstance(event, TurnEnded):
            result = event.result
            error = None
            if result.error is not None:
                error = {"code": result.error.code, "message": result.error.message}
            return [{"type": "turn", "state": result.status, "turn_id": event.turn_id, "error": error}]

        if isinstance(event, QueueChanged):
            return [{"type": "queue", "count": len(event.items)}]

        if isinstance(event, SessionRewound):
            return [{"type": "reset"}]

        return []


def request(item: PendingRequest) -> dict[str, Any]:
    data = _clip(item.data, 8000)
    result = {
        "id": item.id,
        "type": item.type,
        "data": data,
        "sensitive": item.sensitive,
        "call_id": item.call_id,
        "created_at": item.created_at,
    }
    value = cards.from_request(data if isinstance(data, dict) else {})
    if value is not None:
        result["card"] = value
        result["widget"] = cards.widget(value)
    elif item.type == "Takeover":
        value = cards.computer_takeover(
            reason=str((data or {}).get("reason", "需要你接管当前页面")),
            target=str((data or {}).get("target", "browser")),
            url=(data or {}).get("url"), tab_id=(data or {}).get("tab_id"),
            node=(data or {}).get("node"),
        )
        result["card"] = value
        result["widget"] = cards.widget(value)
    return result
