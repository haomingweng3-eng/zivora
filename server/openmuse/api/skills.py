from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from work_agent_sdk.core.messages import ToolResultMessage
from work_agent_sdk.events import TurnEnded

from openmuse.api.common import open_session, own_chat
from openmuse.auth import CurrentUser
from openmuse.db import User
from openmuse.memory_tools import CREDENTIAL
from openmuse.state import app_state

router = APIRouter(prefix="/api/skills")


class SkillIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    body: str = Field(min_length=1, max_length=12000)
    steps: list[str] = Field(default_factory=list, max_length=30)
    reviewed: bool = False
    expected: int | None = None
    chat_id: str | None = None
    turn_id: str | None = None


class RevertIn(BaseModel):
    revision: int = Field(ge=1)
    expected: int = Field(ge=1)


@router.get("")
async def list_skills(user: User = CurrentUser):
    return {"skills": app_state().db.skills(user.id)}


@router.get("/{skill_id}/revisions")
async def revisions(skill_id: str, user: User = CurrentUser):
    rows = app_state().db.skill_revisions(user.id, skill_id)
    if not rows:
        raise HTTPException(404, "Skill not found")
    return {"revisions": rows}


async def _save(body: SkillIn, user, skill_id=None):
    if not body.name.strip() or not body.body.strip():
        raise HTTPException(400, "请填写技能名称和说明。")
    steps = [step.strip() for step in body.steps if step.strip()]
    if body.turn_id or body.chat_id:
        if not body.turn_id or not body.chat_id:
            raise HTTPException(400, "请指定已完成的对话及回合。")
        session = await open_session(own_chat(user, body.chat_id))
        complete = False
        async for event in session.events(live=False):
            if isinstance(event, TurnEnded) and event.turn_id == body.turn_id:
                complete = event.result.status == "completed"
        if not complete:
            raise HTTPException(409, "只有已完成的回合可以沉淀为技能。")
        steps = [item.tool_name for item in await session.history()
                 if isinstance(item, ToolResultMessage) and item.turn_id == body.turn_id and not item.error][:30]
    if len(steps) < 2 or any(len(step) > 300 for step in steps):
        raise HTTPException(400, "请提供至少两个可审阅的步骤。")
    if CREDENTIAL.search("\n".join([body.name, body.body, *steps])):
        raise HTTPException(400, "技能不能包含凭据。")
    try:
        return app_state().db.save_skill(user.id, body.name.strip(), body.body.strip(), steps,
                                         skill_id=skill_id, expected=body.expected,
                                         reviewed=body.reviewed and not body.turn_id)
    except LookupError:
        raise HTTPException(404, "Skill not found") from None
    except ValueError as error:
        raise HTTPException(409, str(error)) from None


@router.post("")
async def create_skill(body: SkillIn, user: User = CurrentUser):
    return await _save(body, user)


@router.put("/{skill_id}")
async def revise_skill(skill_id: str, body: SkillIn, user: User = CurrentUser):
    return await _save(body, user, skill_id)


@router.post("/{skill_id}/revert")
async def revert_skill(skill_id: str, body: RevertIn, user: User = CurrentUser):
    try:
        return app_state().db.revert_skill(user.id, skill_id, body.revision, expected=body.expected)
    except LookupError:
        raise HTTPException(404, "Skill revision not found") from None
    except ValueError as error:
        raise HTTPException(409, str(error)) from None
