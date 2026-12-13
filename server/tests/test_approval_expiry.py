"""Bound approvals expire without manufacturing a user answer or replaying the tool."""
import asyncio
import json
import tempfile
import time
import unittest
from contextvars import ContextVar
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
from work_agent_sdk import Agent, Approval, Runner, tool
from work_agent_sdk.models.base import Finish, Model, TextDelta, ToolCallDelta

from openmuse import policy
from openmuse.api.chats import AnswerIn, answer_request, chat_status, stream_chat
from openmuse.db import Database
from openmuse.state import AppState, set_app_state


class ApprovalExpiryTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db = Database(Path(tmp.name) / "state.db")
        self.addCleanup(db.close)
        self.user = db.create_user("fixture@example.test", "Tester", "unused")
        state = AppState(SimpleNamespace(data_dir=Path(tmp.name)), db)
        set_app_state(state)
        self.addCleanup(set_app_state, None)
        state.relay = SimpleNamespace(last_seq=lambda _: 0)
        self.now = time.time()
        offset = ContextVar("approval_offset", default=0)
        self.enterContext(patch.object(policy, "time", SimpleNamespace(time=lambda: self.now + offset.get())))
        self.decisions = []
        self.calls = []

        @tool(description="Inert fixture, records only an in-memory decision.", parallel=True)
        async def probe(ctx, label: str):
            later = label == "green" and ctx.recorded_step(policy.APPROVAL_STEP) is None
            token = offset.set(30 if later else 0)
            try:
                if label == "untimed":
                    reply = await ctx.wait_for(Approval(title="Ordinary confirmation"))
                else:
                    reply = await policy.bound_approval(
                        ctx, self.user.id, title=label, detail={}, resource={"kind": label}
                    )
                self.decisions.append((label, reply.approved))
                return "recorded"
            finally:
                offset.reset(token)

        class Script(Model):
            async def stream(model, request):
                self.calls.append(request.ctx.session_id)
                last = request.messages[-1]
                if last.role == "user" and last.text in {"blue", "both", "green", "untimed"}:
                    labels = ["blue", "green"] if last.text == "both" else [last.text]
                    for i, label in enumerate(labels):
                        yield ToolCallDelta(index=i, id=f"probe-{len(self.calls)}-{i}", name="probe",
                                            args={"label": label})
                    yield Finish(stop_reason="tool_calls")
                else:
                    yield TextDelta(text="done")
                    yield Finish()

        self.agent = Agent("approval-check", model=Script("offline"), tools=[probe])
        state.runner = await self.enterAsyncContext(
            Runner(agents=[self.agent], data_dir=Path(tmp.name) / "runner")
        )
        self.session = await state.runner.new_session()
        db.add_chat(self.session.id, self.user.id, "Approval")

    async def status(self):
        return await chat_status(self.session.id, self.user)

    async def answer(self, req, approve=True):
        return await answer_request(self.session.id, req.id, AnswerIn(value={"approved": approve}), self.user)

    async def test_exact_deadline_closes_only_old_request_and_never_claims_a_user_decision(self):
        pending = (await self.session.send("both")).pending
        self.assertEqual(len(pending), 2)
        old, recent = sorted(pending, key=lambda p: p.data["detail"]["expires_at"])
        self.now = old.data["detail"]["expires_at"] - .01
        self.assertEqual(len((await self.status())["requests"]), 2)
        self.now = old.data["detail"]["expires_at"]
        for status in await asyncio.gather(self.status(), self.status()):
            self.assertEqual(status["activity"], "waiting")
            self.assertEqual([r["id"] for r in status["requests"]], [recent.id])
        with self.assertRaises(HTTPException) as late:
            await self.answer(old)
        self.assertEqual(late.exception.status_code, 409)
        self.assertEqual(self.decisions, [])
        self.assertEqual(self.calls, [self.session.id])
        self.assertEqual([r.id for r in await self.session.pending()], [recent.id])
        result = await self.session.answer(recent.id, {"approved": False})
        self.assertEqual(result.status, "completed")
        self.assertEqual(self.decisions, [("green", False)])
        self.assertEqual((await self.status())["activity"], "idle")
        closed = [e async for e in self.session.events(live=False)
                  if e.type == "request_closed" and e.request_id == old.id]
        self.assertEqual([(e.status, e.answer) for e in closed], [("expired", None)])

    async def test_click_at_deadline_cancels_without_reentry_or_blocking_next_turn(self):
        request, = (await self.session.send("blue")).pending
        self.now += policy.APPROVAL_SECONDS
        with self.assertRaises(HTTPException) as late:
            await self.answer(request)
        self.assertEqual(late.exception.status_code, 409)
        self.assertEqual((await self.status())["activity"], "idle")
        self.assertFalse(await self.session.pending())
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.decisions, [])
        cancelled, = [m for m in await self.session.history() if m.role == "tool"]
        self.assertEqual((cancelled.status, cancelled.error_code), ("cancelled", "approval_expired"))
        later, = (await self.session.send("green")).pending
        with self.assertRaises(HTTPException):
            await self.answer(request)
        self.assertEqual([item.id for item in await self.session.pending()], [later.id])

    async def test_untimed_approval_remains_pending_and_answerable(self):
        request, = (await self.session.send("untimed")).pending
        self.now += 2 * policy.APPROVAL_SECONDS
        self.assertEqual([q["id"] for q in (await self.status())["requests"]], [request.id])
        await self.session.answer(request.id, {"approved": False})
        self.assertEqual(self.decisions, [("untimed", False)])
        self.assertEqual((await self.status())["activity"], "idle")

    async def test_fresh_and_cursor_reconnect_do_not_revive_expired_card(self):
        request, = (await self.session.send("blue")).pending
        self.now += policy.APPROVAL_SECONDS
        for cursor in (None, 0):
            response = await stream_chat(self.session.id, SimpleNamespace(headers={}), cursor, self.user)
            feed = response.body_iterator
            try:
                async with asyncio.timeout(3):
                    if cursor is None:
                        first = json.loads((await anext(feed)).split("data: ")[1])
                        self.assertEqual((first["activity"], first["requests"]), ("idle", []))
                    async for frame in feed:
                        data = json.loads(frame.split("data: ")[1])
                        self.assertNotEqual(data["type"], "request")
                        if data["type"] == "request_closed":
                            self.assertEqual((data["id"], data["status"]), (request.id, "expired"))
                            break
            finally:
                await feed.aclose()
        self.assertEqual(self.calls, [self.session.id])
        self.assertEqual(self.decisions, [])

    async def test_expired_child_does_not_replay_a_result_as_new_parent_work(self):
        child = await self.session.spawn(self.agent, "blue")
        async with asyncio.timeout(3):
            while (await child.info()).activity != "waiting":
                await asyncio.sleep(.01)
        self.now += policy.APPROVAL_SECONDS
        status = await self.status()
        self.assertEqual((status["activity"], status["requests"], status["workers"]), ("idle", [], []))
        self.assertEqual((await child.info()).activity, "idle")
        self.assertFalse((await self.session.info()).queued)
        result, = [m for m in await self.session.history() if getattr(m, "kind", "") == "agent.result"]
        self.assertEqual((result.data["task_id"], result.data["status"]), (child.id, "cancelled"))
        self.assertEqual(self.calls, [child.id])
        self.assertEqual(self.decisions, [])

