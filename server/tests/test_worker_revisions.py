"""Real task scheduling with inert models. No heuristic tests of language understanding."""
import asyncio
import json
import tempfile
import unittest
from types import SimpleNamespace

from work_agent_sdk import Agent, Approval, Hooks, Runner, tool
from work_agent_sdk.models.base import Finish, Model, TextDelta, ToolCallDelta

from openmuse.work_updates import LiveWorkUpdates, WorkspaceSubagents


class WorkerRevisionTest(unittest.IsolatedAsyncioTestCase):
    async def exercise(self, window):
        entered, release, revised = asyncio.Event(), asyncio.Event(), asyncio.Event()
        original = "归档到橙色文件夹，保留编号，限本地副本。"
        update = "封面改成灰色，其他不变。"
        extra = "只改标题字号，保留刚才的封面要求。"
        inputs, receipts, invocations, decisions = [], [], [], []
        tool_first = {"tool", "terminal", "stop", "waiting", "opening"}

        async def pause():
            entered.set()
            await release.wait()

        class Gate(Hooks):
            async def before_turn_end(self, ctx, message):
                # Deliberately after the real LiveWorkUpdates inbox check.
                if window == "seal":
                    await pause()

        @tool(description="Inert synchronization point.", end_turn=window == "terminal")
        async def sample(ctx):
            invocations.append(ctx.turn_id)
            if window in tool_first - {"waiting"}:
                await pause()
            if window in {"waiting", "opening"}:
                answer = await ctx.wait_for(Approval(title="Inert test confirmation"))
                decisions.append(answer.approved)
            return "offline"

        class Worker(Model):
            async def stream(self, request):
                lines = [m.text for m in request.messages if m.role == "user"]
                inputs.append((request.ctx.turn_id, lines))
                if len(inputs) == 1:
                    if window not in tool_first | {"idle", "seal"}:
                        await pause()
                    if window in tool_first | {"planned"}:
                        yield ToolCallDelta(index=0, id="sample1", name="sample", args={})
                        yield Finish(stop_reason="tool_calls")
                        return
                changed = any(update in line for line in lines)
                if changed and window == "stop_after":
                    revised.set()
                    await asyncio.Event().wait()
                if changed and window == "error":
                    raise RuntimeError("Synthetic failure after reading a correction")
                if not (changed and window == "blank"):
                    yield TextDelta(text="NEW" if changed else "OLD")
                yield Finish()

        class Parent(Model):
            async def stream(self, request):
                last = request.messages[-1]
                call = None
                if last.role == "user" and last.text == "start":
                    call = ("agent", {"type": "workspace_worker", "prompt": "归档\n" + original})
                elif last.role == "user" and last.text in (update, extra):
                    call = ("message_agent", {"agent_id": self.worker, "message": last.text})
                elif last.role == "tool" and last.tool_name == "agent":
                    self.worker = json.loads(last.text)["id"]
                elif last.role == "tool" and last.tool_name == "message_agent":
                    receipts.append(last)
                if call:
                    yield ToolCallDelta(index=0, id=f"{call[0]}-{len(receipts)}", name=call[0], args=call[1])
                    yield Finish(stop_reason="tool_calls")
                else:
                    yield TextDelta(text="recorded")
                    yield Finish()

        worker = Agent("workspace_worker", description="Local work", model=Worker("offline"),
                       tools=[sample], hooks=[LiveWorkUpdates(), Gate()])
        tools = WorkspaceSubagents(background=[worker])
        catalog = await tools.tools(SimpleNamespace(parent_id=None))
        schema = next(t.input_schema for t in catalog if t.name == "message_agent")
        self.assertEqual(set(schema["properties"]), {"agent_id", "message"})
        self.assertEqual(set(schema["required"]), {"agent_id", "message"})
        primary = Agent("parent", model=Parent("offline"), tools=[tools])
        with tempfile.TemporaryDirectory() as tmp:
            async with Runner(agents=[primary], data_dir=tmp) as runner, asyncio.timeout(8):
                root = await runner.new_session()
                await root.send("start")
                child, = await root.children()

                async def settled():
                    while True:
                        child_info, root_info = await child.info(), await root.info()
                        outputs = [m for m in await root.history() if getattr(m, "kind", "") == "agent.result"]
                        if (outputs and child_info.activity == root_info.activity == "idle"
                                and not child_info.queued and not root_info.queued):
                            return outputs
                        await asyncio.sleep(.005)

                try:
                    if window == "idle":
                        await settled()
                    elif window == "waiting":
                        while not await child.pending():
                            await asyncio.sleep(.005)
                        pending, = await child.pending()
                    else:
                        await entered.wait()
                    # The controller answers an unrelated aside directly: no implicit forwarding.
                    await root.send("旁问")
                    self.assertEqual(await child.queue.list(), [])
                    self.assertEqual(receipts, [])
                    if window != "ordinary":
                        await root.send(update)
                    if window == "burst":
                        await root.send(extra)
                    queued = await child.queue.list()
                    if window == "stop":
                        await child.stop()
                    elif window == "waiting":
                        self.assertEqual([p.id for p in await child.pending()], [pending.id])
                        await child.answer(pending.id, {"approved": False})
                    release.set()
                    if window == "stop_after":
                        await revised.wait()
                        await child.stop()
                    result, = await settled()
                    self.assertEqual(result.data["task_id"], child.id)
                    self.assertEqual(json.loads(result.for_model)["id"], child.id)
                    self.assertEqual(await child.queue.list(), [])
                    self.assertEqual(await child.pending(), [])
                    self.assertEqual(len(await root.children()), 1)
                    updates = [m for m in await child.history() if getattr(m, "kind", "") == "work.updated"]
                finally:
                    release.set()

        self.assertEqual(len({turn for turn, _ in inputs}), 1)
        for _, lines in inputs:
            self.assertTrue(any(original in line for line in lines))
            self.assertFalse(any("旁问" in line for line in lines))
        self.assertEqual(decisions, [False] if window == "waiting" else [])
        self.assertEqual(len(invocations), (2 if window == "waiting" else int(window in tool_first)))
        rejected = window in {"seal", "idle", "waiting"}
        amended = window != "ordinary" and not rejected
        count = 2 if window == "burst" else 1
        self.assertEqual(len(receipts), 0 if window == "ordinary" else count)
        self.assertEqual(len(queued), count if amended else 0)
        for receipt in receipts:
            if rejected:
                self.assertEqual((receipt.status, receipt.error_code), ("failed", "revision_closed"))
                self.assertIn("NOT queued", receipt.error)
            else:
                self.assertEqual(receipt.status, "completed")
                self.assertIn("not yet applied", receipt.text)
        consumed = amended and window not in {"terminal", "stop", "opening"}
        self.assertEqual(len(updates), count if consumed else 0)
        if consumed:
            self.assertEqual([m.data["queue_id"] for m in updates], [item.id for item in queued])
            self.assertEqual([m.turn_id for m in updates], [inputs[0][0]] * count)
            delivered = [line for line in inputs[-1][1] if update in line or extra in line]
            self.assertTrue(delivered[0].endswith(update))
            if window == "burst":
                self.assertTrue(delivered[1].endswith(extra))

        outcome = result.data
        shown = json.loads(result.for_model)
        self.assertEqual((outcome["status"], outcome["text"]), (shown["status"], shown["text"]))
        if not amended:
            self.assertEqual((outcome["status"], outcome["text"]), ("completed", "OLD"))
        elif window in {"stop", "stop_after", "error", "terminal", "opening", "blank"}:
            expected = {"stop": "stopped", "stop_after": "stopped", "error": "error"}
            self.assertEqual((outcome["status"], outcome["text"]), (expected.get(window, "rejected"), ""))
            key = "revision_verified" if consumed else "revision_applied"
            self.assertEqual(outcome["data"], {key: False})
            if outcome["status"] == "rejected":
                code = "revision_unverified" if consumed else "revision_unapplied"
                self.assertEqual(outcome["error"]["code"], code)
        else:
            self.assertEqual((outcome["status"], outcome["text"]), ("completed", "NEW"))

    async def test_unrelated_aside_does_not_revise_or_restart(self):
        await self.exercise("ordinary")

    async def test_model_in_flight_revises_before_publication(self):
        await self.exercise("model")

    async def test_in_flight_tool_runs_once_then_revises(self):
        await self.exercise("tool")

    async def test_action_planned_before_correction_is_not_executed(self):
        await self.exercise("planned")

    async def test_two_queued_changes_keep_order_and_original_constraints(self):
        await self.exercise("burst")

    async def test_sealed_window_refuses_without_duplicate_result(self):
        await self.exercise("seal")

    async def test_completed_worker_does_not_silently_restart(self):
        await self.exercise("idle")

    async def test_existing_approval_is_not_replaced_or_answered(self):
        await self.exercise("waiting")

    async def test_approval_opened_after_correction_is_not_assumed_approved(self):
        await self.exercise("opening")

    async def test_terminal_tool_cannot_claim_an_unread_correction(self):
        await self.exercise("terminal")

    async def test_cancel_before_read_does_not_start_another_turn(self):
        await self.exercise("stop")

    async def test_cancel_after_read_does_not_republish_previous_answer(self):
        await self.exercise("stop_after")

    async def test_blank_revision_is_not_the_previous_answer(self):
        await self.exercise("blank")

    async def test_errored_revision_is_not_the_previous_answer(self):
        with self.assertLogs("work_agent_sdk", level="ERROR"):
            await self.exercise("error")
