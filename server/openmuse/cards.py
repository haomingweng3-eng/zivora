"""Structured action cards shared by tool approvals, the transcript and the renderer shim.

A card is a deterministic envelope.  The model never invents one: tools or the
safety hook bind the exact parameters that will be executed, and the card only
describes them.  Every action carries the literal answer the server expects, so
a renderer cannot turn a label into a different operation.
"""
from __future__ import annotations

import hashlib
import json
import secrets
from typing import Any

CARD_KIND = "openmuse.card"
CARD_VERSION = 1
CARD_TYPES = ("email_draft", "calendar_import", "computer_takeover", "file_preview")
MAX_BODY = 4000
MAX_FIELDS = 24


def _digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()[:16]


def _field(key: str, label: str, value: Any, *, fmt: str = "text", sensitive: bool = False) -> dict[str, Any]:
    if isinstance(value, (list, tuple)):
        value = "、".join(str(item) for item in value)
    text = "" if value is None else str(value)
    if fmt == "text" and len(text) > MAX_BODY:
        text = text[: MAX_BODY - 1] + "…"
    return {"key": key, "label": label, "value": text, "format": fmt, "sensitive": sensitive}


def card(
    kind: str,
    *,
    title: str,
    summary: str,
    fields: list[dict[str, Any]],
    actions: list[dict[str, Any]],
    resource: dict[str, Any] | None = None,
    readback: dict[str, Any] | None = None,
    status: str = "needs_approval",
    card_id: str | None = None,
) -> dict[str, Any]:
    if kind not in CARD_TYPES:
        raise ValueError(f"Unknown card type: {kind}")
    if not fields or not actions:
        raise ValueError("A card needs at least one field and one action")
    identity = {"type": kind, "resource": resource or {}, "fields": [f["key"] for f in fields]}
    return {
        "type": kind,
        "version": CARD_VERSION,
        "id": card_id or f"card_{_digest(identity)}_{secrets.token_hex(3)}",
        "status": status,
        "title": title[:120],
        "summary": summary[:500],
        "fields": fields[:MAX_FIELDS],
        "actions": actions[:6],
        "resource": resource or {},
        "readback": readback or {},
    }


def _action(action_id: str, label: str, answer: dict[str, Any], *, style: str = "default") -> dict[str, Any]:
    return {"id": action_id, "label": label, "style": style, "answer": answer}


def email_draft(
    *, recipient: str, subject: str, body: str, attachments: list[str], resource: dict[str, Any],
    from_address: str = "", readback: dict[str, Any] | None = None,
) -> dict[str, Any]:
    fields = [
        _field("from", "发件人", from_address),
        _field("to", "收件人", recipient),
        _field("subject", "主题", subject),
        _field("body", "正文", body),
        _field("attachments", "附件", attachments or "无"),
    ]
    return card(
        "email_draft",
        title="邮件草稿",
        summary="发送前核对收件人、主题、正文和附件。",
        fields=[item for item in fields if item["value"]],
        actions=[
            _action("send", "发送", {"approved": True}, style="primary"),
            _action("discard", "放弃", {"approved": False, "note": "discard"}),
        ],
        resource=resource,
        readback=readback or {"expect": "message_id", "verified": "receipt"},
    )


def calendar_import(
    *, event: dict[str, Any], conflicts: list[str], resource: dict[str, Any],
) -> dict[str, Any]:
    fields = [
        _field("title", "日程标题", event.get("title", "")),
        _field("start", "开始时间", event.get("start", ""), fmt="datetime"),
        _field("end", "结束时间", event.get("end", ""), fmt="datetime"),
        _field("timezone", "时区", event.get("timezone", "")),
        _field("location", "地点", event.get("location", "")),
        _field("notes", "备注", event.get("notes", "")),
        _field("conflicts", "时间冲突", conflicts or "无"),
    ]
    return card(
        "calendar_import",
        title="导入日程",
        summary="确认后写入本地日历，并导出 .ics 文件。",
        fields=[item for item in fields if item["value"]],
        actions=[
            _action("import", "导入日程", {"approved": True}, style="primary"),
            _action("decline", "暂不导入", {"approved": False, "note": "decline"}),
        ],
        resource=resource,
        readback={"expect": "event", "verified": "readback"},
    )


def computer_takeover(
    *, reason: str, target: str = "browser", url: str | None = None,
    tab_id: str | None = None, node: str | None = None,
) -> dict[str, Any]:
    fields = [
        _field("reason", "需要你处理", reason),
        _field("target", "接管目标", "浏览器" if target == "browser" else target),
        _field("page", "当前页面", url or "", fmt="url"),
    ]
    return card(
        "computer_takeover",
        title="需要你接管",
        summary="完成后把控制权交回助手，它会继续核对结果。",
        fields=[item for item in fields if item["value"]],
        actions=[
            _action("done", "已完成接管", {"done": True}, style="primary"),
            _action("cancel", "取消", {"done": False}),
        ],
        resource={"target": target, "tab_id": tab_id, "node": node, "url": url},
        readback={"expect": "continued_turn", "verified": "tool_result"},
    )


def file_preview(
    *, artifact_id: str, name: str, mime: str, size: int, url: str, caption: str = "",
) -> dict[str, Any]:
    downloadable = mime.startswith(("image/", "text/", "application/pdf", "application/json"))
    fields = [
        _field("name", "文件", name),
        _field("type", "类型", mime),
        _field("size", "大小", _size(size)),
        _field("caption", "说明", caption),
        _field("preview", "预览", "可直接预览" if downloadable else "下载后打开"),
    ]
    return card(
        "file_preview",
        title="交付文件",
        summary="文件已通过读回校验，可预览或下载。",
        fields=[item for item in fields if item["value"]],
        actions=[
            _action("open", "打开预览", {"open": True}, style="primary"),
            _action("download", "下载", {"download": True}),
        ],
        resource={"artifact_id": artifact_id, "name": name, "mime": mime, "size": size, "url": url},
        readback={"expect": "sha256", "verified": "readback"},
        status="delivered",
    )


def _size(value: int) -> str:
    if value < 1024:
        return f"{value} B"
    if value < 1024 * 1024:
        return f"{value / 1024:.1f} KB"
    return f"{value / 1024 / 1024:.1f} MB"


def widget(value: dict[str, Any]) -> dict[str, Any]:
    """Project a card onto the Grok widget fields the shim already renders."""
    lines = [f"{field['label']}：{field['value']}" for field in value.get("fields", [])]
    return {
        "prompt": value.get("title", "需要你确认"),
        "options": [{"label": action["label"], "value": action["id"]} for action in value.get("actions", [])],
        "multiSelect": False,
        "allowCustom": False,
        "helpText": "\n".join(lines)[:1200],
        "card": value,
    }


def from_request(data: dict[str, Any]) -> dict[str, Any] | None:
    if isinstance(data, dict):
        value = data.get("card")
        if isinstance(value, dict) and value.get("type") in CARD_TYPES:
            return value
    return None


def action_for(value: dict[str, Any], answer: str | None) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        return None
    for action in value.get("actions", []):
        if action.get("id") == answer or action.get("label") == answer:
            return action
    return None


def validate(value: dict[str, Any]) -> dict[str, Any]:
    """Normalize a card read back from storage or a client; raises ValueError if unusable."""
    if not isinstance(value, dict) or value.get("type") not in CARD_TYPES:
        raise ValueError("Unknown card type")
    fields = value.get("fields")
    actions = value.get("actions")
    if not isinstance(fields, list) or not isinstance(actions, list) or not fields or not actions:
        raise ValueError("Card fields and actions are required")
    ids = {action.get("id") for action in actions}
    for action in actions:
        if action.get("id") not in ids or not isinstance(action.get("answer"), dict):
            raise ValueError("Each card action needs an id and a literal answer")
    return value
