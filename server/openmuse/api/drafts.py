from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from openmuse.auth import CurrentUser
from openmuse.db import User
from openmuse.email_tools import discard_draft_async, send_draft_async

router = APIRouter(prefix="/api")


class SendDraftIn(BaseModel):
    draft: dict[str, Any] | None = None


@router.post("/drafts/{draft_id}/send")
async def send_draft(draft_id: str, body: SendDraftIn | None = None, user: User = CurrentUser):
    try:
        return await send_draft_async(user, draft_id, body.draft if body else None)
    except HTTPException:
        raise
    except Exception as exc:
        code = getattr(exc, "code", None)
        if code == "mailbox_unavailable":
            raise HTTPException(503, str(exc)) from None
        status = 404 if code == "not_found" else 409 if code in {"draft_discarded", "draft_sent", "missing_recipient"} else 500
        raise HTTPException(status, str(exc)) from None


@router.post("/drafts/{draft_id}/discard")
async def discard_draft(draft_id: str, user: User = CurrentUser):
    try:
        return await discard_draft_async(user, draft_id)
    except HTTPException:
        raise
    except Exception as exc:
        code = getattr(exc, "code", None)
        status = 404 if code == "not_found" else 409 if code in {"draft_sent"} else 500
        raise HTTPException(status, str(exc)) from None
