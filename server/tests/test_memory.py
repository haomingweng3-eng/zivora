import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from work_agent_sdk import Agent, Runner, UserMessage
from work_agent_sdk.models.base import Finish, Model, TextDelta

from openmuse.agent import Safety, instructions
from openmuse.api.memory import router
from openmuse.auth import issue_token
from openmuse.db import Database
from openmuse.memory_tools import record_work_log
from openmuse.state import AppState, set_app_state


class OfflineModel(Model):
    def __init__(self):
        super().__init__("offline")
        self.systems = []
        self.messages = []

    async def stream(self, request):
        self.systems.append(request.system)
        self.messages.append([message.text for message in request.messages])
        yield TextDelta(text="好。")
        yield Finish()


class MemoryTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.db = Database(self.directory / "openmuse.db")
        self.addCleanup(self.db.close)
        state = AppState(SimpleNamespace(data_dir=self.directory, mcp_memory=False, timezone="Asia/Shanghai",
                                         app_name="Orca", local=True, files_only=False), self.db)
        app = FastAPI()
        app.include_router(router)
        set_app_state(state)
        self.addCleanup(set_app_state, None)
        self.user = self.db.create_user("owner@example.test", "Owner", "unused")
        self.other = self.db.create_user("other@example.test", "Other", "unused")
        self.docs = self.db.add_bot(self.user.id, "文档助手", "orb", "#76A9FA")["id"]
        self.planner = self.db.add_bot(self.user.id, "行程助手", "orb", "#4ADE80")["id"]
        client = TestClient(app)
        client.headers["Authorization"] = f"Bearer {issue_token(self.user)}"
        self.addCleanup(client.close)
        self.client = client
        other_client = TestClient(app)
        other_client.headers["Authorization"] = f"Bearer {issue_token(self.other)}"
        self.addCleanup(other_client.close)
        self.other_client = other_client
        self.hooks = Safety()
        policy = patch("openmuse.agent.policy.verdict", new=AsyncMock(return_value=("allow", None, None)))
        policy.start()
        self.addCleanup(policy.stop)
        state.browser_handoff.observe_plan = AsyncMock()

    async def model_input(self, chat_id, message, *, source="user"):
        chat = self.db.chat(chat_id)
        turn = SimpleNamespace(source=source)
        ctx = SimpleNamespace(root_id=chat.id, session_id=chat.id, turn=turn, turn_id=message.turn_id,
                              session=SimpleNamespace(trace=AsyncMock(return_value=[])))
        await self.hooks.before_turn(ctx, message)
        req = SimpleNamespace(model="offline", messages=[message], tools=[], system="")
        await self.hooks.before_model(ctx, req)
        return req.system

    async def test_cross_turn_and_account_isolation(self):
        model = OfflineModel()
        agent = Agent("memory-test", model=model, hooks=[self.hooks])
        async with Runner(agents=[agent], data_dir=str(self.directory / "runner")) as runner:
            original = await runner.new_session()
            followup = await runner.new_session()
            planner = await runner.new_session()
            self.db.add_chat(original.id, self.user.id, "文档", bot_id=self.docs)
            self.db.add_chat(followup.id, self.user.id, "文档", bot_id=self.docs)
            self.db.add_chat(planner.id, self.user.id, "行程", bot_id=self.planner)
            self.assertEqual(self.client.post("/api/memory/entities", json={
                "key": "输出格式", "value": "Markdown",
            }).status_code, 200)
            self.assertEqual((await original.send("这次的文件备注写临时编号 249。")).status, "completed")
            self.assertEqual((await original.send("我在这个助手里默认用 CSV。")).status, "completed")
            self.assertTrue(any("249" in message for message in model.messages[-1]))
            query = "这次报告是什么输出格式？"
            self.assertEqual((await followup.send(query)).status, "completed")
            self.assertIn("CSV", model.systems[-1])
            self.assertNotIn("Markdown", model.systems[-1])
            self.assertFalse(any("249" in message for message in model.messages[-1]))
            self.assertEqual((await planner.send(query)).status, "completed")
            self.assertNotIn("CSV", model.systems[-1])
            self.assertIn("Markdown", model.systems[-1])
            self.assertEqual(len(model.systems), 4)
        self.assertEqual(self.other_client.get("/api/memory", params={"bot_id": self.docs}).status_code, 404)
        self.assertEqual(self.other_client.get("/api/memory").json()["entities"], [])

    async def test_assistant_instructions_keep_personas_separate(self):
        self.db.update_bot(self.user.id, self.docs, {"instructions": "以研究员口吻列出处与不确定性。"})
        self.db.update_bot(self.user.id, self.planner, {"instructions": "以行程管家的口吻先讲冲突与可选时段。"})
        model = OfflineModel()
        agent = Agent("persona-test", model=model, instructions=instructions, hooks=[self.hooks])
        async with Runner(agents=[agent], data_dir=self.directory / "persona") as runner:
            for bot in (self.docs, self.planner):
                session = await runner.new_session()
                self.db.add_chat(session.id, self.user.id, "交付结果", bot_id=bot)
                self.assertEqual((await session.send("你是干什么的？")).status, "completed")
        docs, planner = model.systems
        self.assertTrue(docs.startswith(f"You are {self.db.bot(self.user.id, self.docs)['name']},"))
        self.assertTrue(planner.startswith(f"You are {self.db.bot(self.user.id, self.planner)['name']},"))
        self.assertIn(f"profile name is {self.user.name}", docs)
        self.assertIn("列出处与不确定性", docs)
        self.assertNotIn("先讲冲突与可选时段", docs)
        self.assertIn("先讲冲突与可选时段", planner)
        self.assertNotIn("列出处与不确定性", planner)

    async def test_private_instructions_do_not_become_peer_specialties(self):
        from openmuse.api.workspace import router as workspace_router

        self.client.app.include_router(workspace_router)
        docs = "甲：限本助手使用，先给出处。"
        planner = "乙：限本助手使用，先讲冲突。"
        historic = "旧版副本" + "🌊" * 92 + "结尾"
        # Old desktop builds copied description.slice(0, 180), measured in UTF-16 units.
        prefix = historic.encode("utf-16-le")[:360].decode("utf-16-le")
        self.db.update_bot(self.user.id, self.docs, {"instructions": historic, "specialty": prefix})
        explicit = "行程规划"
        self.db.update_bot(self.user.id, self.planner, {"instructions": planner, "specialty": explicit})
        old_client = self.client.post("/api/bots", json={
            "name": "校对", "instructions": "丙：仅供校对", "specialty": "丙：仅供校对",
        })
        self.assertEqual(old_client.status_code, 200)
        self.assertEqual(old_client.json()["specialty"], "")

        model = OfflineModel()
        agent = Agent("profile-test", model=model, instructions=instructions, hooks=[self.hooks])
        async with Runner(agents=[agent], data_dir=self.directory / "profiles") as runner:
            async def prompt(bot, session=None):
                if session is None:
                    session = await runner.new_session()
                    self.db.add_chat(session.id, self.user.id, "任务", bot_id=bot)
                self.assertEqual((await session.send("你的职责？")).status, "completed")
                return session, model.systems[-1]

            active, before = await prompt(self.planner)
            self.assertIn(planner, before)
            self.assertNotIn("旧版副本", before)
            self.assertNotIn("丙：仅供校对", before)
            updated = self.client.patch("/api/bots/" + self.docs, json={"instructions": docs})
            self.assertEqual(updated.status_code, 200)
            self.assertEqual(updated.json()["specialty"], "")
            # A stale client must not replace a real public skill with a private profile.
            edit = self.client.patch("/api/bots/" + self.planner, json={
                "instructions": planner, "specialty": planner,
            })
            self.assertEqual(edit.status_code, 200)
            self.assertEqual(edit.json()["specialty"], explicit)
            _, current = await prompt(self.planner, active)
            _, fresh = await prompt(self.planner)
            for system in (current, fresh):
                self.assertIn(planner, system)
                self.assertNotIn(docs, system)
                self.assertNotIn("旧版副本", system)
            _, other = await prompt(self.docs)
            self.assertIn(docs, other)
            self.assertIn(explicit, other)
            self.assertNotIn(planner, other)

    async def test_manual_correction_and_forget_win_over_replay(self):
        self.db.add_chat("chat", self.user.id, "日程", bot_id=self.planner)
        original = UserMessage(text="我以后都按北京时间。", turn_id="original")
        await self.model_input("chat", original)
        path = "/api/memory/entities/时区"
        old = self.client.get("/api/memory").json()["entities"][0]["revision"]
        self.assertEqual(self.client.patch(path, json={"observations": ["东京时间"], "revision": old}).status_code, 200)
        self.assertEqual(self.client.patch(path, json={"observations": ["北京时间"], "revision": old}).status_code, 409)
        stale = UserMessage(text="我以后都按北京时间。", turn_id="later")
        self.assertIn("东京时间", await self.model_input("chat", stale))
        self.assertEqual(self.client.delete(path).status_code, 200)
        self.assertNotIn("东京时间", await self.model_input("chat", stale))
        self.assertEqual(self.client.get("/api/memory").json()["entities"], [])
        deleted = dict(self.db._one("SELECT * FROM memory_facts WHERE value IS NULL"))
        for field in ("key", "value", "category", "source", "message_id", "source_at"):
            self.assertIsNone(deleted[field])
        self.assertEqual(len(deleted["key_digest"]), 64)
        reopened = Database(self.directory / "openmuse.db")
        self.addCleanup(reopened.close)
        self.assertIsNone(reopened.write_memory(self.user.id, None, "时区", "北京时间", "偏好",
                                                source="explicit", source_at=original.created_at))
        self.assertEqual(self.client.post("/api/memory/entities", json={
            "key": "时区", "value": "伦敦时间",
        }).status_code, 200)

    async def test_local_only_extraction_and_bounded_prompt(self):
        self.db.add_chat("chat", self.user.id, "报告", bot_id=self.docs)
        await self.model_input("chat", UserMessage(text="我以后都按北京时间。", turn_id="schedule"), source="schedule")
        self.assertEqual(self.client.patch("/api/memory/auto", json={"enabled": False}).status_code, 200)
        await self.model_input("chat", UserMessage(text="我以后都按北京时间。", turn_id="off"))
        self.assertEqual(self.client.get("/api/memory").json()["entities"], [])
        for index in range(6):
            self.client.post("/api/memory/entities", json={"key": f"报告{index}", "value": "X" * 18})
        self.client.post("/api/memory/entities", json={"key": "报告超长", "value": "长" * 400})
        system = await self.model_input("chat", UserMessage(text="帮我做一份报告", turn_id="report"))
        line = next(line for line in system.splitlines() if line.startswith("Memory data: "))
        self.assertLessEqual(len(line.encode("utf-8")) + 2, 256)
        records = json.loads(line.removeprefix("Memory data: ").split(" [", 1)[0])
        self.assertTrue(0 < len(records) <= 4)
        self.assertFalse(any(record["key"] == "报告超长" for record in records))

    def test_migrate_existing_facts_once(self):
        legacy = self.directory / "memory"
        legacy.mkdir()
        path = legacy / f"bot-{self.docs}.json"
        path.write_text(json.dumps([{"key": "报告", "value": "CSV", "updated_at": "2026-12-01T12:00:00"}]))
        query = {"bot_id": self.docs}
        response = self.client.get("/api/memory", params=query)
        self.assertEqual(response.json()["entities"][0]["observations"], ["CSV"])
        self.assertEqual(self.client.delete("/api/memory/entities/报告", params=query).status_code, 200)
        self.assertEqual(self.client.get("/api/memory", params=query).json()["entities"], [])

    def test_work_log_is_dated_deduplicated_and_credential_free(self):
        entry = record_work_log(self.user.id, self.docs, "为杭州出差整理三日行程并交付 PDF")
        self.assertIsNotNone(entry)
        self.assertEqual(entry["category"], "工作记录")
        self.assertTrue(entry["key"].startswith("工作记录 "))
        self.assertIsNone(record_work_log(self.user.id, self.docs, "为杭州出差整理三日行程并交付 PDF"))

        hidden = record_work_log(self.user.id, self.docs, "提交周报 password: hunter2")
        self.assertIsNotNone(hidden)
        self.assertIn("[已隐去]", hidden["value"])
        self.assertNotIn("hunter2", hidden["value"])
        self.assertEqual(len(self.db.memories(self.user.id, self.docs)), 2)
        self.assertEqual(self.db.memories(self.user.id, self.planner), [])
        self.assertIsNone(record_work_log(self.user.id, None, "没有 Bot 时不应记录"))

    async def test_work_log_recall_answers_vague_follow_up(self):
        self.db.add_chat("docs-chat", self.user.id, "文档", bot_id=self.docs)
        self.db.add_chat("planner-chat", self.user.id, "行程", bot_id=self.planner)
        record_work_log(self.user.id, self.docs, "为下周杭州出差整理三日行程并交付 PDF")

        system = await self.model_input("docs-chat", UserMessage(text="继续上次那个", turn_id="next"))
        line = next(line for line in system.splitlines() if line.startswith("Memory data: "))
        self.assertLessEqual(len(line.encode("utf-8")) + 2, 256)
        records = json.loads(line.removeprefix("Memory data: ").split(" [", 1)[0])
        logs = [record for record in records if record["key"].startswith("工作记录")]
        self.assertEqual(len(logs), 1)
        self.assertIn("杭州", logs[0]["value"])
        self.assertEqual(logs[0]["scope"], "bot")

        other = await self.model_input("planner-chat", UserMessage(text="继续上次那个", turn_id="next"))
        self.assertNotIn("杭州", other)

    async def test_turn_end_logs_substantial_work_once(self):
        self.db.add_chat("chat", self.user.id, "文档", bot_id=self.docs)
        history = [SimpleNamespace(role="tool", tool_name="browser_read_page", turn_id="turn")]
        ctx = SimpleNamespace(root_id="chat", session_id="chat", turn=SimpleNamespace(source="user"),
                              turn_id="turn", session=SimpleNamespace(history=AsyncMock(return_value=history)))
        message = SimpleNamespace(id="answer", text="已核对官网票价并整理三天路线，关键时间如下。")
        await self.hooks.before_turn_end(ctx, message)
        records = self.db.memories(self.user.id, self.docs)
        self.assertEqual([record["category"] for record in records], ["工作记录"])
        await self.hooks.before_turn_end(ctx, message)
        self.assertEqual(len(self.db.memories(self.user.id, self.docs)), 1)

        history.append(SimpleNamespace(role="assistant", kind="openmuse.file", turn_id="turn"))
        await self.hooks.before_turn_end(ctx, SimpleNamespace(id="again", text="报告已交付，请查收。"))
        self.assertEqual(len(self.db.memories(self.user.id, self.docs)), 1)

    async def test_search_work_log_finds_cross_bot_chat_and_work_log(self):
        from openmuse.memory_tools import record_work_log, search_work_log

        self.db.add_chat("guide-chat", self.user.id, "日常总管", bot_id=self.planner)
        self.db.add_chat("disney-chat", self.user.id, "出行攻略", bot_id=self.docs)
        self.db._db.execute("UPDATE chats SET preview=? WHERE id=?",
                            ("青岛出发 1月15日去上海迪士尼，两人预算约6000", "disney-chat"))
        self.db._db.commit()
        record_work_log(self.user.id, self.docs, "调研了魔搭和 AMD 开发者激励计划 2.0，领取了100小时免费额度")
        ctx = SimpleNamespace(root_id="guide-chat", session_id="guide-chat",
                              turn=SimpleNamespace(source="user"))
        res_disney = json.loads(await search_work_log.function(ctx, "我不是聊过上海迪士尼吗"))
        self.assertGreaterEqual(res_disney["count"], 1)
        self.assertEqual(res_disney["matches"][0]["source"], "chat_history")
        self.assertIn("1月15日", res_disney["matches"][0]["summary"])

        res_amd = json.loads(await search_work_log.function(ctx, "之前有没有搞过AMD活动"))
        self.assertGreaterEqual(res_amd["count"], 1)
        self.assertEqual(res_amd["matches"][0]["source"], "work_log")
        self.assertIn("AMD", res_amd["matches"][0]["summary"])
