"""Device binding is tested entirely offline; no browser, shell or model is invoked."""
import tempfile
import unittest
from contextlib import asynccontextmanager
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from fastapi import HTTPException
from work_agent_sdk import Agent, BrowserService, Device, Local, Runner, ToolError
from work_agent_sdk.browser.service import BoundBrowser
from work_agent_sdk.models.base import Model

from openmuse.api import connectors, control
from openmuse.api.common import create_chat, utility_chat
from openmuse.config import Settings
from openmuse.db import Database
from openmuse.resources import OpenMuseStore, guard_resource, session_resources
from openmuse.state import AppState, set_app_state


class OfflineModel(Model):
    async def stream(self, request):
        raise AssertionError("No model traffic in binding tests")
        yield  # pragma: no cover


class ExecutionTargetTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.db = Database(root / "app.db")
        self.addCleanup(self.db.close)
        self.owner = self.db.create_user("demo@example.test", "Example", "unused")
        self.db.set_device_paired(self.owner.id, True)
        settings = Settings(
            model="offline", model_api="offline", dashscope_base_url=None, compatible_base_url="", thinking="",
            data_dir=root, public_url=None, timezone="UTC", workspace_path=str(root / "work"), node="device",
            sandbox_network=[], sandbox_deny_home=True, browser_deny=[], browser_headless=True,
            computer_deny=[], files_only=True,
        )
        self.state = AppState(settings=settings, db=self.db, relay=Mock())
        set_app_state(self.state)
        self.addCleanup(set_app_state, None)
        self.connected = True
        self.opened = []

        async def context(browser):
            self.opened.append((browser.owner, browser.node))
            return SimpleNamespace(tab=AsyncMock())

        handle = patch.object(BoundBrowser, "browser_context", context)
        handle.start()
        self.addCleanup(handle.stop)

    @property
    def user(self):
        return self.db.user(self.owner.id)

    @asynccontextmanager
    async def run_device(self, mode="device", guarded=True):
        settings = self.state.settings = replace(self.state.settings, node=mode)
        runner = Runner(
            agents=[Agent("openmuse", model=OfflineModel("offline"))],
            data_dir=settings.runner_dir, store=OpenMuseStore(settings, self.db),
            nodes=[Local(), Device(self.user.device, wait=0)],
            resource_guard=guard_resource if guarded else None,
        )
        async with runner:
            self.state.runner = runner
            status = {self.user.device: {"online": True, "browser": True, "screen": True, "os": "linux"}}
            with patch.object(runner.nodes, "status", AsyncMock(return_value=status)), \
                 patch.object(runner.nodes, "is_online", lambda name: name == "local" or self.connected), \
                 patch("openmuse.nodes._local_status", return_value={"online": True, "browser": True, "screen": True}):
                yield runner

    async def assert_denied(self, session, name, code):
        self.assertFalse(await session.resource_allowed(name))
        with self.assertRaises(ToolError) as cm:
            await session.resource(name)
        self.assertEqual(cm.exception.code, code)

    async def test_restart_local_to_paired_does_not_open_old_browser(self):
        async with self.run_device("local") as runner:
            chat = await create_chat(self.user, "old local")
            child = await (await runner.session(chat.id)).spawn("openmuse")
        async with self.run_device() as runner:
            root = await runner.session(chat.id)
            delegated = await runner.session(child.id)
            service = runner.service(BrowserService)
            with patch.object(service, "bind", wraps=service.bind) as bind:
                self.assertEqual(await control.browser_status(chat.id, self.user),
                                 {"browser": "unavailable", "available": False})
                for endpoint in (control.wake_browser, connectors.open_webmail):
                    with self.assertRaises(HTTPException) as cm:
                        await endpoint(chat.id, self.user)
                    self.assertEqual(cm.exception.status_code, 409)
                for session in (root, delegated):
                    for name in ("browser", "computer", "workspace"):
                        await self.assert_denied(session, name, "target_changed")
                bind.assert_not_awaited()
            self.assertEqual(self.opened, [])
            # Conversation history remains available; this is not a blanket session ban.
            self.assertEqual((await root.info()).metadata["node"], "local")

    async def test_same_alias_new_pairing_is_not_the_old_task_even_from_cache(self):
        async with self.run_device() as runner:
            chat = await create_chat(self.user, "first pairing")
            root = await runner.session(chat.id)
            child = await root.spawn("openmuse")
            original = self.user
            old_utility = await utility_chat(original)
            self.assertEqual((await child.info()).metadata["execution_target"],
                             {"node": original.device, "paired_at": original.device_paired_at})
            self.assertEqual(await control.wake_browser(chat.id, original), {"ok": True})
            self.assertEqual((await child.browser()).node, original.device)
            self.db.set_device_paired(original.id, False)
            await self.assert_denied(root, "browser", "target_changed")
            self.db.set_device_paired(original.id, True)
            self.assertEqual(self.user.device, original.device)
            self.assertNotEqual(self.user.device_paired_at, original.device_paired_at)
            for session in (root, child, await root.spawn("openmuse")):
                await self.assert_denied(session, "browser", "target_changed")
            self.assertFalse((await control.browser_status(chat.id, original))["available"])
            self.assertNotEqual((await utility_chat(self.user)).id, old_utility.id)
            new = await create_chat(self.user, "new pairing")
            self.assertEqual(await control.wake_browser(new.id, self.user), {"ok": True})
            self.assertEqual(self.opened, [(chat.id, original.device), (new.id, original.device)])

    async def test_offline_then_online_scope_revocation_and_same_target_restart(self):
        async with self.run_device() as runner:
            chat = await create_chat(self.user, "existing")
            session = await runner.session(chat.id)
            self.connected = False  # Local is still available; it must not be used.
            for name in ("workspace", "browser", "computer"):
                await self.assert_denied(session, name, "node_offline")
            self.connected = True
            self.assertEqual((await session.browser()).node, self.user.device)
            self.db.update_settings(self.user.id, {"scopes": {"personal": {"browser": False, "computer_suspended": True}}})
            await self.assert_denied(session, "browser", "resource_disabled")
            await self.assert_denied(session, "computer", "resource_disabled")
            self.db.update_settings(self.user.id, {"scopes": {}})
        async with self.run_device() as runner:
            self.assertTrue((await control.browser_status(chat.id, self.user))["available"])
            self.assertEqual(await control.wake_browser(chat.id, self.user), {"ok": True})
            self.assertEqual(self.opened, [(chat.id, self.user.device)])
        async with self.run_device("local") as runner:
            await self.assert_denied(await runner.session(chat.id), "workspace", "target_changed")

    async def test_no_probe_before_authorization_or_after_revocation(self):
        async with self.run_device() as runner:
            chat = await create_chat(self.user, "control")
            root = await runner.session(chat.id)
            child = await root.spawn("openmuse")
            service = runner.service(BrowserService)
            ws = SimpleNamespace(query_params={"chat_id": chat.id, "target": "browser"},
                                 accept=AsyncMock(), send_json=AsyncMock(), close=AsyncMock())
            with patch.object(control, "websocket_user", AsyncMock(return_value=self.user)):
                with patch.object(service, "bind", wraps=service.bind) as bind:
                    self.connected = False
                    await control.control(ws)
                    bind.assert_not_awaited()
                    self.connected = True
                ws.query_params["work_id"] = child.id

                async def revoke_on_input():
                    self.db.set_device_paired(self.user.id, False)
                    return {"type": "input", "action": "key", "text": "Enter"}

                ws.receive_json = revoke_on_input
                with patch.object(BoundBrowser, "user_input", AsyncMock()) as send:
                    await control.control(ws)
                    send.assert_not_awaited()
                self.assertEqual(ws.send_json.await_args.args[0]["type"], "closed")
            self.assertEqual(self.opened, [])

    async def test_browser_reset_does_not_rebind_profile_after_restart(self):
        async with self.run_device("local") as runner:
            chat = await create_chat(self.user, "local")
            await control.wake_browser(chat.id, self.user)
            self.db.update_settings(self.user.id, {"browser_profile": 2})
            await self.assert_denied(await runner.session(chat.id), "browser", "browser_changed")
        async with self.run_device("local") as runner:
            await self.assert_denied(await runner.session(chat.id), "browser", "browser_changed")
            fresh = await create_chat(self.user, "new")
            await control.wake_browser(fresh.id, self.user)
            self.assertEqual(self.opened, [(chat.id, "local"), (fresh.id, "local")])

    async def test_legacy_sessions_and_default_sdk_behavior(self):
        async with self.run_device() as runner:
            old = await runner.new_session(resources=session_resources(self.user, self.state.settings),
                                           metadata={"user_id": self.user.id, "node": "device"})
            self.db.add_chat(old.id, self.user.id, "legacy")
            await self.assert_denied(old, "browser", "target_changed")
        async with self.run_device("local") as runner:
            bot_id = self.db.ensure_default_bot(self.user.id)["id"]
            old = await runner.new_session(resources=session_resources(self.user, self.state.settings, bot_id),
                                           metadata={"user_id": self.user.id, "node": "local"})
            self.db.add_chat(old.id, self.user.id, "legacy")
            self.assertTrue(await old.resource_allowed("browser"))
            self.assertEqual((await old.browser()).node, "local")
        async with self.run_device(guarded=False) as runner:
            unrelated = await runner.new_session(resources=session_resources(self.user, self.state.settings))
            self.assertEqual((await unrelated.browser()).node, self.user.device)


    async def test_restart_preserves_child_workspace_and_download_target(self):
        async with self.run_device("local") as runner:
            chat = await create_chat(self.user, "workspace")
            root = await runner.session(chat.id)
            child = await root.spawn("openmuse")
            expected = (await root.browser()).session_ref.resources
            self.assertEqual((await child.browser()).session_ref.resources, expected)
            self.assertIn(f"/bots/{chat.bot_id}", expected["workspace"]["path"])
        async with self.run_device("local") as runner:
            resumed = await runner.session(child.id)
            actual = (await resumed.browser()).session_ref.resources
            self.assertEqual(actual["workspace"]["path"], expected["workspace"]["path"])
            self.assertEqual(actual["browser"]["download_dir"], expected["browser"]["download_dir"])

    async def test_utility_browser_and_existing_delegation_workspace_remain_usable(self):
        async with self.run_device() as runner:
            utility = await utility_chat(self.user)
            self.assertEqual((await utility_chat(self.user)).id, utility.id)
            self.assertEqual((await (await runner.session(utility.id)).browser()).node, self.user.device)
            job = await create_chat(self.user, "delegation", hidden=True, metadata={"delegation_job": "job-1"})
            worker = await runner.session(job.id)
            self.assertTrue(await worker.resource_allowed("workspace"))
            self.assertFalse(await worker.resource_allowed("browser"))
            self.assertFalse(await worker.resource_allowed("computer"))


    async def test_first_pairing_or_conflicting_resource_config_never_retargets_existing_task(self):
        self.db.set_device_paired(self.user.id, False)
        async with self.run_device() as runner:
            chat = await create_chat(self.user, "before pairing")
            session = await runner.session(chat.id)
            await self.assert_denied(session, "browser", "target_unpaired")
            self.db.set_device_paired(self.user.id, True)
            await self.assert_denied(session, "browser", "target_changed")
            valid = await create_chat(self.user, "paired")
            metadata = (await (await runner.session(valid.id)).info()).metadata
            misbound = await runner.new_session(
                resources=session_resources(self.user, replace(self.state.settings, node="local"), valid.bot_id),
                metadata=metadata,
            )
            self.db.add_chat(misbound.id, self.user.id, "conflicting", bot_id=valid.bot_id)
            for name in ("browser", "computer", "workspace"):
                await self.assert_denied(misbound, name, "target_changed")

    async def test_revoke_while_binding_and_reuse_verified_target_after_reenable(self):
        async with self.run_device() as runner:
            chat = await create_chat(self.user, "race")
            root = await runner.session(chat.id)
            service = runner.service(BrowserService)
            original = service.bind

            async def revoke_during_bind(ref):
                browser = await original(ref)
                self.db.update_settings(self.user.id, {"browser": False})
                return browser

            with patch.object(service, "bind", revoke_during_bind):
                with self.assertRaises(ToolError) as cm:
                    await root.browser()
                self.assertEqual(cm.exception.code, "resource_disabled")
            await self.assert_denied(root, "browser", "resource_disabled")
            self.db.update_settings(self.user.id, {"browser": True})
            self.assertEqual((await root.browser()).node, self.user.device)


    async def test_workspace_root_change_does_not_move_an_existing_task(self):
        async with self.run_device("local") as runner:
            chat = await create_chat(self.user, "original workspace")
            child = await (await runner.session(chat.id)).spawn("openmuse")
            original = self.state.settings.workspace_path
            initial = (await child.browser()).session_ref.resources
        self.state.settings = replace(self.state.settings, workspace_path=original + "-other")
        async with self.run_device("local") as runner:
            for session_id in (chat.id, child.id):
                session = await runner.session(session_id)
                await self.assert_denied(session, "workspace", "workspace_changed")
                await self.assert_denied(session, "browser", "workspace_changed")
            fresh = await create_chat(self.user, "new workspace")
            self.assertTrue(await (await runner.session(fresh.id)).resource_allowed("workspace"))
        self.state.settings = replace(self.state.settings, workspace_path=original)
        async with self.run_device("local") as runner:
            resumed = await runner.session(child.id)
            self.assertEqual((await resumed.browser()).session_ref.resources, initial)

    async def test_application_runner_checks_tool_invocation_after_revocation(self):
        import main
        from work_agent_sdk import tool
        from work_agent_sdk.models.base import Finish, TextDelta, ToolCallDelta
        from openmuse.state import app_state

        calls = []

        @tool(description="Read the configured test node label only; never open a browser.", requires=["browser"])
        async def test_target(ctx):
            calls.append(ctx.browser.node)
            return ctx.browser.node

        class Script(Model):
            step = 0

            async def stream(self, request):
                self.step += 1
                if self.step in (1, 3):
                    yield ToolCallDelta(id=f"probe{self.step}", name="test_target", args={})
                    yield Finish(stop_reason="tool_calls")
                else:
                    yield TextDelta(text="end")
                    yield Finish()

        settings = replace(self.state.settings, node="local", data_dir=self.state.settings.data_dir / "app")
        model = Script("offline")
        agent = Agent("openmuse", model=model, tools=[test_target])
        with patch.object(main, "load_settings", return_value=settings), \
             patch.object(main, "make_model", return_value=model), \
             patch.object(main, "build_agent", return_value=agent):
            async with main.lifespan(main.app):
                state = app_state()
                user = state.db.create_user("test@example.test", "Tester", "unused")
                chat = await create_chat(user, "application")
                state.db.rename_chat(chat.id, "application", titled=True)  # no concurrent title generation
                session = await state.runner.session(chat.id)
                await session.send("first")
                self.assertEqual(calls, ["local"])
                state.db.update_settings(user.id, {"browser": False})
                await session.send("retry")
                self.assertEqual(calls, ["local"])
                receipts = [m for m in await session.history() if m.role == "tool"]
                self.assertEqual([m.error_code for m in receipts], [None, "resource_disabled"])
