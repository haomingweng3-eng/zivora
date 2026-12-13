"""Exercise the real ASGI request boundary with two inert target substitutes."""
import asyncio
import tempfile
import unittest
from contextlib import asynccontextmanager
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
from work_agent_sdk import Agent, Scheduler, ScheduleService, tool
from work_agent_sdk.browser.service import BoundBrowser
from work_agent_sdk.models.base import Finish, Model, TextDelta, ToolCallDelta

import main
from openmuse.auth import current_user
from openmuse.config import Settings
from openmuse.db import Database
from openmuse.state import app_state


class ExecutionTargetRequestTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.settings = Settings(
            model="offline", model_api="offline", dashscope_base_url=None, compatible_base_url="", thinking="",
            data_dir=root, public_url=None, timezone="UTC", workspace_path=str(root / "work"), node="device",
            sandbox_network=[], sandbox_deny_home=True, browser_deny=[], browser_headless=True,
            computer_deny=[], files_only=True, device_location="cloud",
        )
        db = Database(self.settings.database)
        try:
            self.user = db.create_user("example@example.test", "Fixture", "unused")
            db.set_device_paired(self.user.id, True)
        finally:
            db.close()
        self.manifest = {"online": True, "browser": True, "screen": False, "os": "linux"}
        self.effects = []
        self.model_calls = []

    @asynccontextmanager
    async def application(self, node="device"):
        settings = replace(self.settings, node=node)
        effects, calls = self.effects, self.model_calls

        class Script(Model):
            async def stream(self, request):
                calls.append(True)
                if len(calls) % 2:
                    yield ToolCallDelta(id=f"check{len(calls)}", name="read_label", args={})
                    yield Finish(stop_reason="tool_calls")
                else:
                    yield TextDelta(text="ok")
                    yield Finish()

        @tool(description="Report the configured node only. Do not open a browser.", requires=["browser"])
        async def read_label(ctx):
            effects.append(ctx.browser.node)
            return ctx.browser.node

        async def owner():
            return app_state().db.user(self.user.id)

        async def inert_browser(resource):
            async def tab(_):
                effects.append(resource.node)
            return SimpleNamespace(tab=tab)

        model = Script("offline")
        agent = Agent("openmuse", model=model, tools=[read_label, Scheduler(timezone="UTC")])
        with patch.object(main, "load_settings", return_value=settings), \
             patch.object(main, "make_model", return_value=model), \
             patch.object(main, "build_agent", return_value=agent), \
             patch.dict(main.app.dependency_overrides, {current_user: owner}), \
             patch.object(BoundBrowser, "browser_context", inert_browser), \
             patch("openmuse.nodes._local_status", return_value=self.manifest):
            async with main.lifespan(main.app):
                state = self.state = app_state()
                nodes = state.runner.nodes
                self.assertEqual(set(nodes.names()), {"local", self.user.device})
                with patch.object(nodes, "is_online", side_effect=lambda name: name in {"local", self.user.device}), \
                     patch.object(nodes, "status", AsyncMock(return_value={self.user.device: self.manifest})):
                    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app),
                                                base_url="http://fixture.invalid", trust_env=False) as client:
                        yield client

    async def test_mismatch_or_ambiguous_input_never_creates_a_session(self):
        async with self.application() as api:
            runner = self.state.runner
            with patch.object(runner, "new_session", wraps=runner.new_session) as create, \
                 patch.object(runner, "session", wraps=runner.session) as load, \
                 patch.object(runner.nodes, "status", wraps=runner.nodes.status) as status:
                for selector in (
                    {"execution_target": "local"}, {"execution_target": "cloud"}, {"execution_target": "user-2"},
                    {"execution_target": " user-1 "}, {"execution_target": ""}, {"execution_target": None},
                    {"execution_target": True}, {"execution_target": {"node": "user-1"}},
                    {"target": "local"}, {"target": "local", "execution_target": self.user.device},
                    {"target_id": "local"}, {"executionTarget": "local"},
                ):
                    with self.subTest(selector=selector):
                        reply = await api.post("/api/chats", json={"title": "reject", **selector})
                        self.assertIn(reply.status_code, (409, 422), reply.text)
                create.assert_not_called()
                load.assert_not_called()
                status.assert_not_called()
            self.assertEqual(self.state.db.chats(self.user.id), [])
            self.assertEqual(self.model_calls, [])
            self.assertEqual(self.effects, [])

    async def test_reject_before_delivery_file_access_schedule_or_browser_work(self):
        async with self.application() as api:
            chat = (await api.post("/api/chats", json={"title": "already here"})).json()["id"]
            runner = self.state.runner
            session = await runner.session(chat)
            schedules = runner.service(ScheduleService)
            cases = (
                (f"/api/chats/{chat}/messages", {"text": "do it", "attachments": ["never-read"]}),
                (f"/api/chats/{chat}/requests/not-a-request", {"value": "yes"}),
                ("/api/schedules", {"chat_id": chat, "prompt": "do it", "every_minutes": 60}),
                ("/api/routines", {"prompt": "do it", "repeat": "hourly"}),
                (f"/api/control/wake/{chat}", {}),
                (f"/api/connectors/mail/{chat}/open", {}),
            )
            with patch.object(runner, "new_session", wraps=runner.new_session) as create, \
                 patch.object(runner, "session", wraps=runner.session) as load, \
                 patch.object(self.state.db, "upload", side_effect=AssertionError("attachment touched")) as upload, \
                 patch.object(schedules, "create", side_effect=AssertionError("schedule dispatched")) as schedule, \
                 patch.object(BoundBrowser, "perform", side_effect=AssertionError("browser performed")) as perform:
                for path, body in cases:
                    with self.subTest(path=path):
                        reply = await api.post(path, json={**body, "execution_target": "local"})
                        self.assertEqual(reply.status_code, 409, reply.text)
                        self.assertIn("工作电脑", reply.json()["detail"])
                for mocked in (create, load, upload, schedule, perform):
                    mocked.assert_not_called()
            self.assertEqual(await session.history(), [])
            self.assertEqual(self.model_calls, [])
            self.assertEqual(self.effects, [])

    async def test_accepted_id_reaches_one_actual_sdk_tool_legacy_omission_still_works(self):
        async with self.application() as api:
            current = (await api.get("/api/device")).json()
            self.assertEqual((current["name"], current["target"]), ("user-1", "cloud"))
            selection = {"execution_target": current["name"]}
            chat = (await api.post("/api/chats", json={"title": "matched", **selection})).json()["id"]
            self.state.db.rename_chat(chat, "matched", titled=True)
            root = await self.state.runner.session(chat)
            child = await root.spawn("openmuse")
            pin = (await root.info()).metadata["execution_target"]
            self.assertEqual(pin["node"], current["name"])
            self.assertEqual((await child.info()).metadata["execution_target"], pin)
            reply = await api.post(f"/api/chats/{chat}/messages", json={"text": "check", **selection})
            self.assertEqual(reply.status_code, 200, reply.text)
            async with asyncio.timeout(4):
                while len(self.model_calls) != 2:
                    await asyncio.sleep(.01)
            self.assertEqual(self.effects, ["user-1"])
            # A request without a selector still follows the pre-existing API, even when offline.
            self.manifest["online"] = False
            legacy = await api.post("/api/chats", json={"title": "legacy", "client_label": "ignored"})
            self.assertEqual(legacy.status_code, 200, legacy.text)
            self.assertEqual((await api.post("/api/chats")).status_code, 200)

    async def test_same_id_repair_or_global_mode_change_never_retargets_an_existing_chat(self):
        async with self.application() as api:
            selection = {"execution_target": self.user.device}
            chat = (await api.post("/api/chats", json=selection)).json()["id"]
            self.state.db.set_device_paired(self.user.id, True)
            retry = await api.post(f"/api/chats/{chat}/messages", json={"text": "old", **selection})
            self.assertEqual(retry.status_code, 409, retry.text)
            fresh = await api.post("/api/chats", json=selection)
            self.assertEqual(fresh.status_code, 200, fresh.text)
        async with self.application("local") as api:
            self.assertEqual((await api.post("/api/chats", json=selection)).status_code, 409)
            self.assertEqual((await api.post("/api/chats", json={"execution_target": "cloud"})).status_code, 409)
            local = {"execution_target": "local"}
            reply = await api.post(f"/api/chats/{chat}/messages", json={"text": "stale", **local})
            self.assertEqual(reply.status_code, 409, reply.text)
            fresh = (await api.post("/api/chats", json=local)).json()["id"]
            self.assertEqual((await api.post(f"/api/control/wake/{fresh}", json=local)).status_code, 200)
            self.assertEqual(self.effects, ["local"])
            self.assertEqual(self.model_calls, [])

    async def test_matching_id_is_not_approval_to_use_an_unavailable_or_disabled_node(self):
        async with self.application() as api:
            selection = {"execution_target": self.user.device}
            for flag in ({"online": False}, {"online": True, "paused": True}):
                self.manifest.update(flag)
                self.assertEqual((await api.post("/api/chats", json=selection)).status_code, 409)
            self.manifest["paused"] = False
            self.state.db.update_settings(self.user.id, {"browser": False})
            self.assertEqual((await api.post("/api/chats", json=selection)).status_code, 409)
            self.state.db.update_settings(self.user.id, {"browser": True})
            self.state.db.set_device_paired(self.user.id, False)
            self.assertEqual((await api.post("/api/chats", json=selection)).status_code, 409)
            self.assertEqual(self.state.db.chats(self.user.id), [])
            self.assertEqual(self.model_calls, [])
            self.assertEqual(self.effects, [])

    async def test_query_is_not_a_second_selector_and_schema_does_not_advertise_null(self):
        async with self.application() as api:
            schemas = main.app.openapi()["components"]["schemas"]
            for model in ("ChatIn", "MessageIn", "ScheduleIn", "RoutineIn", "AnswerIn", "TargetRequest"):
                field = schemas[model]["properties"]["execution_target"]
                self.assertEqual(field["type"], "string")
                self.assertNotIn("execution_target", schemas[model].get("required", []))
            for key in ("execution_target", "target"):
                r = await api.post("/api/chats", params={key: "local"}, json={"execution_target": self.user.device})
                self.assertEqual(r.status_code, 422, r.text)
            self.assertEqual(self.state.db.chats(self.user.id), [])

    async def test_pair_rotates_during_availability_probe_without_creating_any_session(self):
        async with self.application() as api:
            runner = self.state.runner

            async def re_pair():
                self.state.db.set_device_paired(self.user.id, True)
                return {self.user.device: self.manifest}

            with patch.object(runner.nodes, "status", re_pair), \
                 patch.object(runner, "new_session", wraps=runner.new_session) as create:
                reply = await api.post("/api/chats", json={"execution_target": self.user.device})
                self.assertEqual(reply.status_code, 409, reply.text)
                create.assert_not_called()
            self.assertEqual(await runner.sessions(), [])
            self.assertEqual(self.effects, [])

    async def test_explicit_group_request_does_not_promise_a_separate_peers_workspace(self):
        async with self.application() as api:
            primary = self.state.db.ensure_default_bot(self.user.id)
            peer = self.state.db.ensure_guide_bot(self.user.id)
            room = {"member_ids": [primary["id"], peer["id"]]}
            selected = {"execution_target": self.user.device}
            self.assertEqual((await api.post("/api/chats", json={**room, **selected})).status_code, 409)
            chat = (await api.post("/api/chats", json=room)).json()["id"]
            with patch("openmuse.collaboration.dispatch", AsyncMock()) as dispatch:
                reply = await api.post(f"/api/chats/{chat}/messages",
                                       json={"text": "@" + peer["name"] + " 请处理", **selected})
                self.assertEqual(reply.status_code, 409, reply.text)
                dispatch.assert_not_called()
            self.assertEqual(self.model_calls, [])
