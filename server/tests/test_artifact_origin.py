"""A completed worker attachment keeps its request even if a later aside arrived first."""
import asyncio
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

from work_agent_sdk import Agent, Local, Runner, UserMessage
from work_agent_sdk.models.base import Finish, Model, TextDelta, ToolCallDelta
from work_agent_sdk.workspace.service import WorkspaceService

from openmuse.artifact_tools import delivery_request_id, find_saved_artifacts, load_saved_artifact
from openmuse.config import load_settings
from openmuse.db import Database
from openmuse.document_tools import save_csv
from openmuse.resources import workspace_for
from openmuse.state import AppState, set_app_state
from openmuse.work_updates import WorkspaceSubagents


class ArtifactOriginTest(unittest.IsolatedAsyncioTestCase):
    async def test_exact_version_keeps_its_own_prompt_after_aside_and_restart(self):
        initial, aside, edit = "鸟类观测只取整数", "顺便写一句关于云的话", "把数量改成五"
        entered, resume = asyncio.Event(), asyncio.Event()
        evidence = "original_request_for_reference_only"
        old = None
        restored = []

        class Script(Model):
            async def stream(self, request):
                # Workspace resources append a context note after the actual user input.
                msg = next((m for m in reversed(request.messages)
                            if m.role != "user" or m.text in (initial, aside, edit, "restore")
                            or "Workspace deliverable: csv" in m.text), request.messages[-1])
                op = None
                if request.ctx.parent_id and msg.role == "user":
                    entered.set()
                    await resume.wait()
                    op = ("save_csv", dict(path="birds.csv", header=["count"], rows=[["4"]]))
                elif msg.role == "user" and msg.text == initial:
                    op = ("agent", dict(type="workspace_worker", prompt="鸟类统计\n" + initial, deliverable="csv"))
                elif msg.role == "user" and msg.text == edit:
                    op = ("save_csv", dict(path="birds.csv", header=["count"], rows=[["5"]], revision_of=old))
                elif msg.role == "user" and msg.text == "restore":
                    op = ("load_saved_artifact", {"artifact_id": old})
                elif msg.role == "tool" and msg.tool_name == "load_saved_artifact":
                    restored.append(json.loads(msg.text))
                if op:
                    yield ToolCallDelta(id=request.ctx.turn_id, name=op[0], args=op[1])
                    yield Finish(stop_reason="tool_calls")
                else:
                    yield TextDelta(text="Done")
                    yield Finish()

        model = Script("offline")
        worker = Agent("workspace_worker", description="local", model=model, tools=[save_csv])
        agent = Agent("main", model=model, tools=[WorkspaceSubagents(background=[worker]), save_csv, load_saved_artifact])
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            settings = replace(load_settings(), data_dir=root, workspace_path=str(root / "files"), node="local", files_only=True)
            db = Database(root / "db")
            self.addCleanup(db.close)
            state = AppState(settings, db)
            set_app_state(state)
            self.addCleanup(set_app_state, None)
            user = db.create_user("offline@example.test", "Offline", "unused")

            def runner():
                return Runner(agents=[agent], data_dir=root / "runner", nodes=[Local()], services=[WorkspaceService()])

            async with runner() as state.runner, asyncio.timeout(8):
                chat = await state.runner.new_session(resources={"workspace": workspace_for(user, settings)})
                db.add_chat(chat.id, user.id, "Observations")
                await chat.send(initial)
                self.assertEqual(len(await chat.children()), 1)
                await entered.wait()
                try:
                    await chat.send(aside)
                finally:
                    resume.set()
                while not any(getattr(m, "kind", "") == "agent.result" for m in await chat.history()):
                    await asyncio.sleep(.01)
                history = await chat.history()
                origin, other = [m for m in history if m.role == "user"]
                file, = [m for m in history if getattr(m, "kind", "") == "openmuse.file"]
                old = file.data["id"]
                self.assertEqual(file.data["request_message_id"], origin.id)
                self.assertNotEqual(file.data["request_message_id"], other.id)
                await chat.send(edit)

            async with runner() as state.runner, asyncio.timeout(8):
                chat = await state.runner.session(chat.id)
                ctx = SimpleNamespace(root_id=chat.id)
                found = json.loads(await find_saved_artifacts.function(ctx, query="birds.csv"))["artifacts"]
                self.assertEqual([(x["revision"], x[evidence]) for x in found], [(2, edit), (1, initial)])
                await chat.send("restore")
                self.assertEqual((restored[-1]["artifact_id"], restored[-1][evidence]), (old, initial))
                # Pre-fix receipts have a delivery key but no root request id.
                legacy = {**file.data, "request_message_id": None}
                await chat.update_message(file.id, data=legacy)
                await chat.send("restore")
                self.assertEqual(restored[-1][evidence], initial)
                db.update_settings(user.id, {"memory": False})
                await chat.send("restore")
                self.assertNotIn(evidence, restored[-1])

    async def test_unknown_or_reused_worker_does_not_guess_the_only_request(self):
        prompt = UserMessage(text="first", turn_id="root-1")
        first = UserMessage(text="worker", turn_id="child-1")
        child = SimpleNamespace(history=AsyncMock(return_value=[first]),
                                info=AsyncMock(return_value=SimpleNamespace(metadata={"_sdk_root_turn_id": "root-1"})))
        self.assertIsNone(await delivery_request_id([prompt], "child-2", worker=child))
        self.assertIsNone(await delivery_request_id([prompt], "unrelated"))
        ambiguous = [prompt, UserMessage(text="second", turn_id="root-1")]
        self.assertIsNone(await delivery_request_id(ambiguous, "child-1", worker=child))
