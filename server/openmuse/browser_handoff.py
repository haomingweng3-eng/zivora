"""One input owner per user's shared browser, across chats and clients."""
import asyncio
import json
from collections import defaultdict
from contextlib import asynccontextmanager
from typing import Annotated, Any

from pydantic import BaseModel, Field
from work_agent_sdk import BrowserUse, Tool, ToolError
from work_agent_sdk.core.messages import TextPart, ToolResult


class BrowserStep(BaseModel):
    action: str = Field(
        description=(
            "Browser action name without 'browser_' prefix, e.g. "
            "'navigate', 'left_click', 'type', 'key', 'form_input', 'scroll', 'wait', 'read_page', 'get_page_text', 'screenshot'."
        )
    )
    args: dict[str, Any] = Field(default_factory=dict, description="Arguments for that browser action")


class BrowserHandoff:
    def __init__(self):
        self._locks = defaultdict(asyncio.Lock)
        self._human = set()
        self._versions = defaultdict(int)
        self._plans = {}

    async def claim(self, user_id):
        if user_id in self._human:
            return False
        self._human.add(user_id)
        try:
            await self._locks[user_id].acquire()
        except BaseException:
            self._human.discard(user_id)
            raise
        return True

    def release(self, user_id):
        self._versions[user_id] += 1
        self._human.remove(user_id)
        self._locks[user_id].release()

    async def observe_plan(self, user_id, session_id):
        # Planning and unrelated work stay available during human takeover.
        # Actual browser actions still serialize on the input lock below.
        self._plans[session_id] = self._versions[user_id]

    @asynccontextmanager
    async def agent_action(self, user_id, session_id):
        planned = self._plans.get(session_id, self._versions[user_id])
        async with self._locks[user_id]:
            if planned != self._versions[user_id]:
                raise ToolError(
                    'The user took control after this plan was created. Read the current page before planning another action.',
                    code='user_took_control',
                )
            yield


class CoordinatedBrowserUse(BrowserUse):
    def __init__(self, *, takeover: bool = True) -> None:
        super().__init__(takeover=takeover)
        self._batch_tool = Tool(
            self._run_batch,
            name="browser_batch",
            description=(
                "Execute 2 to 8 browser actions sequentially in a single turn (e.g. navigate -> form_input -> key -> left_click -> read_page) "
                "to avoid slow one-action-per-turn round trips. Stops early on any error or human takeover and returns the latest page state."
            ),
            annotations={"read_only": False, "destructive": True, "open_world": True},
        )

    async def tools(self, context):
        items = await super().tools(context)
        if items:
            items.append(self._batch_tool)
        return items

    async def _run_batch(
        self,
        ctx,
        steps: Annotated[list[BrowserStep], Field(min_length=1, max_length=8, description="Ordered browser steps to run")],
        read_after: Annotated[bool, Field(description="Automatically read page text/structure after the final step if not already reading")] = True,
    ) -> ToolResult:
        summary: list[str] = []
        observations = []
        last_result: ToolResult | None = None
        reading = {"read_page", "get_page_text", "find"}
        for idx, step in enumerate(steps, start=1):
            member = step.action.strip().removeprefix("browser_")
            if member not in self._members:
                raise ToolError(f"Unknown browser action '{step.action}' at step {idx}", code="invalid_arguments")
            if member in {"left_click", "double_click", "triple_click", "key"}:
                await self._check_batch_submit(ctx, member, step.args, idx)
            last_result = await self.perform(ctx, member, dict(step.args))
            summary.append(f"{idx}. browser_{member}: ok")
            if member in reading and idx < len(steps):
                observations.extend(last_result.content)
            if member in ("navigate", "left_click", "key") and idx < len(steps):
                await asyncio.sleep(0.35)

        if read_after and steps and steps[-1].action.strip().removeprefix("browser_") not in (*reading, "screenshot"):
            if "read_page" in self._members:
                try:
                    last_result = await self.perform(ctx, "read_page", {})
                    summary.append("auto. browser_read_page: ok")
                except ToolError as error:
                    if error.code != "browser_error":
                        raise
                    completed = "; ".join(summary)
                    raise ToolError(
                        f"Browser actions already ran ({completed}), but the page could not be read: {error}. "
                        "Inspect the current page before repeating any action.",
                        code="browser_readback_failed",
                    ) from error

        header = TextPart(text="Batch completed:\n" + "\n".join(summary))
        if last_result is None:
            return ToolResult(content=[header])
        return ToolResult(content=[header, *observations, *last_result.content], data=last_result.data)

    async def _check_batch_submit(self, ctx, member, args, index):
        from openmuse.agent import rule_decision, user_of
        from work_agent_sdk.core.messages import ToolCall

        user = await user_of(ctx)
        if user is None:
            raise ToolError("无法确认浏览器操作者。", code="no_user")
        decision, rule = rule_decision(
            user.settings.get("approval_rules") or [], ToolCall(id=ctx.call.id, name=f"browser_{member}", args=args),
        )
        if decision == "deny":
            raise ToolError(rule.get("reason") or "当前规则禁止这一步操作。", code="rule_denied")
        browser = await ctx.resource("browser")
        target = await browser.targets(member, args)
        if decision == "ask" or target.get("submits"):
            raise ToolError(
                f"批次停在第 {index} 步。保留已执行的步骤，请单独发起这一步以显示确认卡。",
                code="approval_required",
            )

    async def _run(self, browser, member, args, *, takeover):
        from openmuse.state import app_state
        state = app_state()
        chat = state.db.chat(browser.session_ref.root_id)
        if chat is None:
            raise ToolError('Could not find the browser owner', code='no_user')
        async with state.browser_handoff.agent_action(chat.user_id, browser.owner):
            return await super()._run(browser, member, args, takeover=takeover)
