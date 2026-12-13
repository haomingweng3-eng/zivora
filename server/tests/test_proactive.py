from __future__ import annotations

import asyncio
import tempfile
import unittest
import datetime as dt
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from zoneinfo import ZoneInfo

from work_agent_sdk import Agent, Reply, Runner, ScheduleService, tool
from work_agent_sdk.core.events import TurnEnded
from work_agent_sdk.models.base import Finish, Model, ToolCallDelta

from openmuse.agent import Safety
from openmuse.db import Database
from openmuse.files import save_upload, upload_path
from openmuse.proactive import deliver_due, notification_due, observe_page, render_briefing
from openmuse.relay import Relay
from openmuse.state import AppState, set_app_state
from openmuse.ui import Converter


class ProactiveTest(unittest.TestCase):
    def test_outbound_policy_payload_drops_credentials_without_dropping_destination(self):
        from openmuse.policy import redact_outbound
        cleaned = redact_outbound({
            "target": "https://user:secret@example.test/submit?token=abc123",
            "headers": {"Authorization": "Bearer private-value", "Cookie": "session=private"},
            "fields": {"password": "private", "comment": "hello"},
        })
        self.assertEqual(cleaned["target"], "https://example.test/submit")
        self.assertNotIn("private", str(cleaned))
        self.assertEqual(cleaned["fields"]["comment"], "hello")

    def test_goal_merges_sources_and_rejects_stale_replays(self):
        with tempfile.TemporaryDirectory() as root:
            db = Database(Path(root) / "openmuse.db")
            self.addCleanup(db.close)
            user = db.create_user("goal@example.test", "用户", "unused")
            db.add_chat("guide", user.id, "报名")
            goal = db.create_goal(user.id, "guide", "补录")
            for source, key, observed, fields, label in [
                ("watch", "page1", 100, {"deadline": "周五 17:00"}, "校务公告"),
                ("webhook", "notice1", 110, {"deadline": "周六 17:00", "status": "开放"}, "报名系统"),
                ("delegate", "job1", 120, {"status": "名单公示"}, "文档助手"),
                ("webhook", "notice0", 105, {"deadline": "周五 17:00"}, "旧记录"),
                ("webhook", "notice1", 130, {"status": "开放"}, "重放"),
            ]:
                db.observe_goal(user.id, "guide", source, key, observed, fields, {"label": label})
            stored = db.goal_for_chat(user.id, "guide")
            self.assertEqual(stored["id"], goal["id"])
            self.assertEqual(stored["facts"]["deadline"]["value"], "周六 17:00")
            self.assertEqual(stored["facts"]["status"]["value"], "名单公示")
            changes = [row["payload"] for row in db.due_briefings(200)]
            self.assertEqual(len(changes), 2)
            self.assertIn("周五 17:00 → 周六 17:00", changes[0]["summary"])
            self.assertEqual(changes[1]["evidence"]["label"], "文档助手")

    def test_followup_report_has_context_and_does_not_repeat_after_page_flaps(self):
        with tempfile.TemporaryDirectory() as root:
            db = Database(Path(root) / "openmuse.db")
            self.addCleanup(db.close)
            user = db.create_user("followup@example.test", "用户", "unused")
            db.add_chat("guide", user.id, "日常总管")
            def scan(text, now):
                observe_page(db, user, "guide", "job", "https://example.test/course", text, now=now,
                             title="选课办", contains="补录报名开放", topic="数据库补录")
            old = "补录公告\n补录还未开始"
            updated = "补录公告\n补录报名开放\n适用对象：首轮未录取的学生\n申请材料：校园卡\n截止时间：周六 17:00"
            scan(old, 1000)
            scan(updated, 1001)
            [brief] = db.due_briefings(2000)
            report = render_briefing(brief["payload"])
            for value in ("数据库补录", "首轮未录取的学生", "校园卡", "周六 17:00", "https://example.test/course"):
                self.assertIn(value, report)
            db.finish_briefing(brief["id"])
            scan(old, 2001)
            scan(updated, 2002)
            self.assertFalse(db.due_briefings(3000))
            scan(updated.replace("周六 17:00", "周日 17:00"), 2100)
            [changed] = db.due_briefings(3100)
            self.assertIn("周日 17:00", render_briefing(changed["payload"]))

    def test_keyword_watch_requires_a_new_match_and_cancels_retracted_notices(self):
        with tempfile.TemporaryDirectory() as root:
            db = Database(Path(root) / "openmuse.db")
            self.addCleanup(db.close)
            user = db.create_user("condition@example.test", "测试", "unused")
            db.add_chat("guide", user.id, "日常总管")
            def scan(body, now):
                observe_page(db, user, "guide", "enrolment", "https://example.test/notice",
                             "选课公告\n" + body, now=now, title="选课公告", contains="补录报名开放")
            scan("补录报名开放：第一批", 1000)
            scan("补录报名开放：第一批\n页面新增其他通知", 1001)
            self.assertFalse(db.due_briefings(2000))
            scan("第一批报名结束", 1002)
            scan("补录报名开放：第二批", 1003)
            scan("补录报名开放：第二批，周五 17:00 截止", 1004)
            scan("第二批通知撤回", 1005)
            self.assertFalse(db.due_briefings(2000))
            scan("补录报名开放：第三批，周六 17:00 截止", 1006)
            scan("补录报名开放：第三批，周六 17:00 截止\nrequest-id: abc123", 1010)
            [notice] = db.due_briefings(2000)
            report = render_briefing(notice["payload"])
            self.assertIn("补录报名开放：第三批，周六 17:00 截止", report)
            self.assertNotIn("request-id", report)

    def test_revision_noise_and_duplicate(self):
        with tempfile.TemporaryDirectory() as root:
            db = Database(Path(root) / "openmuse.db")
            self.addCleanup(db.close)
            user = db.create_user("demo@example.test", "测试", "unused")
            db.add_chat("guide", user.id, "日常总管")
            samples = [
                ("选课公告\n退选截止：周五 16:00\nrequest-id: abc123", 1000),
                ("选课公告\n退选截止：周五 16:00\nrequest-id: def456", 1005),
                ("选课公告\n退选截止：周五 17:00\nrequest-id: ghi789", 1010),
                ("选课公告\n退选截止：周五 17:00\nrequest-id: jkl000", 1015),
            ]
            for text, now in samples:
                observe_page(db, user, "guide", "watch-1", "https://example.test/notice", text, now=now)
            self.assertEqual(db.due_briefings(1909), [])
            [notice] = db.due_briefings(1910)
            report = render_briefing(notice["payload"])
            self.assertTrue(report.startswith("选课公告把退选截止改到了周五 17:00"))
            self.assertIn("[选课公告](https://example.test/notice)", report)
            self.assertIn("要我把新截止时间加进日历，说一声就行", report)
            self.assertNotIn("request-id", report)


CSV = b"method,behavior\nwrite_text,overwrite\n"


class OfflineModel(Model):
    def __init__(self, tool_name=None):
        super().__init__("offline")
        self.tool_name = tool_name
        self.calls = 0

    async def stream(self, request):
        self.calls += 1
        if self.tool_name is None:
            raise AssertionError("The browser watcher should not call a model")
        yield ToolCallDelta(index=0, id=f"tool_{self.calls}", name=self.tool_name, args={"index": self.calls})
        yield Finish(stop_reason="tool_use")


class RuntimeTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        db = Database(self.root / "openmuse.db")
        self.addCleanup(db.close)
        settings = SimpleNamespace(data_dir=self.root, uploads_dir=self.root / "uploads", timezone="Asia/Shanghai")
        self.state = AppState(settings, db)
        self.user = db.create_user("owner@example.test", "用户", "unused")
        set_app_state(self.state)
        self.addCleanup(set_app_state, None)
        self.state.browser_handoff.observe_plan = AsyncMock()
        watcher = patch("openmuse.agent.policy.verdict", new=AsyncMock(return_value=("allow", "", "test")))
        watcher.start()
        self.addCleanup(watcher.stop)

    async def await_turn_count(self, session, expected):
        async with asyncio.timeout(3):
            while True:
                completed = [event async for event in session.events(live=False) if isinstance(event, TurnEnded)]
                if len(completed) >= expected:
                    return completed[-1].result
                await asyncio.sleep(0.01)

    async def test_external_event_auth_filter_pause_and_replay(self):
        from fastapi import FastAPI
        from httpx import ASGITransport, AsyncClient
        from work_agent_sdk import Hooks
        from openmuse.api.activity import router
        from openmuse.auth import issue_token

        received = []
        class EventWorker(Hooks):
            async def before_turn(self, ctx, message):
                received.append(message.data["external_event"])
                return Reply("已核对构建结果，测试通过。")

        model = OfflineModel()
        schedules = ScheduleService()
        async with Runner(agents=[Agent("openmuse", model=model, hooks=[EventWorker()])],
                          services=[schedules], data_dir=self.root / "sdk") as runner:
            self.state.runner = runner
            self.state.relay = Relay(self.state)
            session = await runner.new_session()
            self.state.db.add_chat(session.id, self.user.id, "项目跟进")
            self.state.db.create_goal(self.user.id, session.id, "构建跟进")
            observe_page(self.state.db, self.user, session.id, "baseline", "https://example.test/build",
                         "构建公告\n状态：等待", now=time.time() - 60)
            self.state.relay.start()
            self.addAsyncCleanup(self.state.relay.stop)
            app = FastAPI()
            app.include_router(router)
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                owner = {"Authorization": f"Bearer {issue_token(self.user)}"}
                response = await client.post("/api/schedules", headers=owner, json={
                    "chat_id": session.id, "prompt": "核对构建结果", "event_type": "build.completed",
                })
                self.assertEqual(response.status_code, 200, response.text)
                record = response.json()
                path = record["webhook"]["path"]
                sender = {"Authorization": "Bearer " + record["webhook"]["key"]}
                event = {"id": "build-42", "type": "build.completed", "title": "构建 42 结束", "details": "校验通过",
                         "status": "通过"}
                self.assertEqual((await client.post(path, json=event, headers=owner)).status_code, 404)
                self.assertEqual((await client.post(path, json={**event, "type": "build.started"}, headers=sender)).status_code, 204)
                accepted = await asyncio.gather(*(client.post(path, json=event, headers=sender) for _ in range(2)))
                self.assertEqual([response.status_code for response in accepted], [202, 202])
                await self.await_turn_count(session, 1)
                await client.post(f"/api/schedules/{record['schedule']['id']}/pause", headers=owner)
                self.assertEqual((await client.post(path, json={**event, "id": "build-43"}, headers=sender)).status_code, 409)
                self.assertEqual(received, [event])
                async with asyncio.timeout(3):
                    while self.state.db.goal_for_chat(self.user.id, session.id)["facts"]["status"]["value"] != "通过":
                        await asyncio.sleep(.02)
                self.assertEqual(len(self.state.db.goal_evidence(self.user.id, session.id)), 2)
                self.assertEqual(model.calls, 0)
            await self.state.relay.stop()

    async def test_conditional_schedule_respects_its_instruction_without_calling_model(self):
        model = OfflineModel()
        schedule = ScheduleService()
        async with Runner(agents=[Agent("openmuse", model=model, hooks=[Safety()])],
                          services=[schedule], data_dir=self.root / "sdk") as runner:
            self.state.runner = runner
            session = await runner.new_session()
            self.state.db.add_chat(session.id, self.user.id, "选课公告")
            watch = await schedule.create(session.id, "监控 https://example.test/notice ，出现「补录报名开放」再提醒",
                                          every_minutes=60)
            samples = ["选课公告\n暂未发布任何通知", "选课公告\n系统因维护暂时关闭", "选课公告\n补录报名开放：周六截止"]
            with patch("openmuse.routine_watch.read_page", new=AsyncMock(side_effect=[
                {"text": item, "title": "选课公告"} for item in samples
            ])):
                for index in range(1, 4):
                    await schedule.run_now(watch.id)
                    self.assertEqual((await self.await_turn_count(session, index)).text, "[quiet]")
                    due = self.state.db.due_briefings(time.time() + 901)
                    self.assertEqual(len(due), int(index == 3))
            self.assertEqual(due[0]["payload"]["summary"], "补录报名开放：周六截止")
            self.assertEqual(model.calls, 0)

    async def test_explicit_followup_uses_prior_link_and_reuses_schedule(self):
        seed = "这个是公告 https://example.test/course"
        class SeededSafety(Safety):
            async def before_turn(self, ctx, message):
                if getattr(message, "text", None) == seed:
                    return Reply("收到公告链接。")
                return await super().before_turn(ctx, message)

        model = OfflineModel()
        schedules = ScheduleService()
        async with Runner(agents=[Agent("openmuse", model=model, hooks=[SeededSafety()])],
                          services=[schedules], data_dir=self.root / "sdk") as runner:
            self.state.runner = runner
            session = await runner.new_session()
            self.state.db.add_chat(session.id, self.user.id, "补录事项")
            await session.send(seed)
            request = "帮我持续关注这个公告，事项「数据库补录」，出现「补录报名开放」再提醒"
            for _ in range(2):
                result = await session.send(request)
                self.assertIn("我会继续关注数据库补录", result.text)
            [job] = await schedules.list(session.id)
            self.assertIn("https://example.test/course", job.prompt)
            self.assertIn("事项「数据库补录」", job.prompt)
            self.assertEqual(job.every_minutes, 15)
            self.assertEqual(model.calls, 0)

    async def test_scheduled_page_updates_original_chat_without_sending_message(self):
        model = OfflineModel()
        agent = Agent("openmuse", model=model, hooks=[Safety()])
        schedule = ScheduleService()
        text = [
            "选课公告\n退选截止：周五 16:00\nrequest-id: abc123",
            "选课公告\n退选截止：周五 16:00\nrequest-id: def456",
            "选课公告\n退选截止：周五 17:00\nrequest-id: ghi789",
            "选课公告\n退选截止：周五 17:00\nrequest-id: jkl000",
        ]
        async with Runner(agents=[agent], services=[schedule], data_dir=self.root / "sdk") as runner:
            self.state.runner = runner
            self.state.relay = Relay(self.state)
            session = await runner.new_session()
            self.state.db.add_chat(session.id, self.user.id, "选课公告")
            self.state.relay.start()
            try:
                watch = await schedule.create(session.id, "[orca-watch] https://example.test/notice", every_minutes=60)
                with patch("openmuse.routine_watch.read_page", new=AsyncMock(side_effect=[{"text": item} for item in text])):
                    for index in range(1, 5):
                        await schedule.run_now(watch.id)
                        result = await self.await_turn_count(session, index)
                        self.assertEqual(result.text, "[quiet]")

                now = time.time()
                self.assertFalse(self.state.db.due_briefings(now))
                self.assertEqual(len(self.state.db.due_briefings(now + 901)), 1)
                await deliver_due(self.state, now=now + 901)
                await deliver_due(self.state, now=now + 901)
                history = await session.history()
                self.assertTrue(all(message.role != "user" for message in history))
                [notice] = [message for message in history if getattr(message, "kind", "") == "openmuse.coordinator_report"]
                converted = Converter().message(notice)
                self.assertTrue(converted["text"].startswith("选课公告把退选截止改到了周五 17:00。"))
                self.assertTrue(self.state.db.chat(session.id).proactive_unread)
                self.assertEqual(model.calls, 0)
            finally:
                await self.state.relay.stop()

    async def test_timeout_delivers_existing_csv_and_stops_slow_tool(self):
        state = self.state
        saved_ids = []

        @tool(description="Offline fixture that saves an artifact before blocking.")
        async def produce_file(ctx, index: int) -> str:
            saved = save_upload(self.user.id, "pathlib.csv", CSV, chat_id=ctx.root_id, from_agent=True)
            saved_ids.append(saved["id"])
            await asyncio.sleep(10)
            self.fail("the SDK should interrupt the slow tool before it finishes")

        model = OfflineModel("produce_file")
        agent = Agent("openmuse", model=model, hooks=[Safety()], tools=[produce_file])
        async with Runner(agents=[agent], data_dir=self.root / "sdk") as runner:
            state.runner = runner
            state.relay = Relay(state)
            session = await runner.new_session()
            state.db.add_chat(session.id, self.user.id, "文档任务")
            state.db.rename_chat(session.id, "文档任务", titled=True)
            state.relay.start()
            try:
                with patch("openmuse.policy.MANUAL_ACTIVE_SECONDS", 0.35):
                    async with asyncio.timeout(3):
                        result = await session.send("整理成表格")
                self.assertEqual(result.error.code, "time_budget")
                async with asyncio.timeout(3):
                    while True:
                        reports = [message for message in await session.history()
                                   if getattr(message, "kind", None) == "openmuse.coordinator_report"]
                        if reports:
                            break
                        await asyncio.sleep(0.01)
                [report] = reports
                self.assertEqual([file["id"] for file in report.data["files"]], saved_ids)
                self.assertEqual(upload_path(self.user.id, saved_ids[0]).read_bytes(), CSV)
                from fastapi import FastAPI
                from httpx import ASGITransport, AsyncClient
                from openmuse.api.chats import router
                from openmuse.auth import issue_token

                app = FastAPI()
                app.include_router(router)
                auth = {"Authorization": "Bearer " + issue_token(self.user)}
                async with AsyncClient(transport=ASGITransport(app=app), base_url="http://local", headers=auth) as client:
                    response = await client.get("/api/uploads/" + saved_ids[0])
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.content, CSV)
                self.assertIn("已附上做好的1份文件", Converter().message(report)["text"])
                self.assertEqual(model.calls, 1)
            finally:
                await state.relay.stop()

    async def test_budget_and_bound_approval(self):
        from work_agent_sdk import ToolError
        from openmuse import policy

        db = self.state.db
        for _ in range(18):
            self.assertTrue(db.reserve_model_step("root", "turn", 18))
        self.assertFalse(db.reserve_model_step("root", "turn", 18))
        night = dt.datetime(2026, 12, 10, 22, 30, tzinfo=ZoneInfo("Asia/Shanghai")).timestamp()
        self.assertEqual(notification_due(self.user.settings, night, "Asia/Shanghai"), night)
        morning = dt.datetime(2026, 12, 11, 8, 0, tzinfo=ZoneInfo("Asia/Shanghai")).timestamp()
        self.assertEqual(notification_due({"briefing_quiet": True}, night, "Asia/Shanghai"), morning)

        values = {}
        async def step(key, create):
            return values.setdefault(key, create())

        ctx = SimpleNamespace(session_id="chat", turn_id="turn",
                              call=SimpleNamespace(id="call", name="calendar", args={"title": "选课"}),
                              step=step, wait_for=AsyncMock(return_value=SimpleNamespace(approved=True)))
        args = {"title": "写入日历", "detail": {"截止": "周五 17:00"}, "resource": {"deadline": "周五 17:00"}}
        self.assertTrue((await policy.bound_approval(ctx, self.user.id, **args)).approved)
        with self.assertRaisesRegex(ToolError, "已使用"):
            await policy.bound_approval(ctx, self.user.id, **args)
        with self.assertRaisesRegex(ToolError, "已经变更"):
            await policy.bound_approval(ctx, self.user.id, **(args | {"resource": {"deadline": "周五 18:00"}}))
        values[policy.APPROVAL_STEP]["expires"] = 0
        with self.assertRaisesRegex(ToolError, "已过期"):
            await policy.bound_approval(ctx, self.user.id, **args)

    async def test_outbound_denial_and_expiry_leave_target_unchanged(self):
        from work_agent_sdk import ToolError
        from openmuse.policy import APPROVAL_STEP, authorize_outbound

        target = self.root / "calendar-receipt"
        saved = {}
        async def step(key, create):
            if key not in saved:
                saved[key] = create()
            return saved[key]
        ctx = SimpleNamespace(session_id="account", turn_id="task",
                              call=SimpleNamespace(id="action", name="calendar", args={"title": "报名"}),
                              step=step, recorded_step=saved.get,
                              wait_for=AsyncMock(return_value=SimpleNamespace(approved=False)))

        async def write():
            await authorize_outbound(ctx, self.user.id, action="calendar.write", target="local-calendar",
                                     params={"deadline": "周六 17:00"}, title="添加截止时间", detail={})
            target.write_text("written")

        with self.assertRaisesRegex(ToolError, "未批准"):
            await write()
        self.assertFalse(target.exists())
        saved[APPROVAL_STEP]["expires"] = 0
        ctx.wait_for.return_value = SimpleNamespace(approved=True)
        with self.assertRaisesRegex(ToolError, "已过期"):
            await write()
        self.assertFalse(target.exists())

    async def test_routine_limits_decisions_and_skips_expired_queue_items(self):
        from work_agent_sdk import CustomMessage

        @tool(description="Offline read-only calendar fixture.", annotations={"read_only": True})
        async def list_calendar_events(ctx, index: int) -> str:
            return f"读到第 {index} 条记录"

        model = OfflineModel("list_calendar_events")
        agent = Agent("openmuse", model=model, hooks=[Safety()], tools=[list_calendar_events])
        async with Runner(agents=[agent], data_dir=self.root / "sdk") as runner:
            session = await runner.new_session()
            self.state.db.add_chat(session.id, self.user.id, "例行")
            now = time.time()
            expired = await session.send(
                CustomMessage("schedule.fired", for_model="检查日程", data={"prompt": "检查日程"}),
                source="schedule", metadata={"scheduled_at": now - 91, "deadline": now - 1},
            )
            self.assertEqual(expired.text, "[quiet]")
            self.assertEqual(model.calls, 0)
            result = await session.send(
                CustomMessage("schedule.fired", for_model="检查日程", data={"prompt": "检查日程"}),
                source="schedule", metadata={"scheduled_at": now, "deadline": now + 90},
            )
            self.assertEqual(result.error.code, "step_budget")
            self.assertEqual(model.calls, 8)

    async def test_parent_and_child_consume_the_same_root_budget(self):
        from work_agent_sdk.models.base import TextDelta

        state = self.state
        reservations = []

        @tool(description="Run one worker within the parent budget.")
        async def run_worker(ctx, index: int) -> str:
            child = await ctx.tasks.spawn("offline_worker")
            await ctx.step("fixture.reserve", lambda: reservations.extend(
                state.db.reserve_model_step(ctx.root_id, ctx.turn_id, 18) for _ in range(16)
            ))
            result = await ctx.tasks.wait(child, "整理已授权资料")
            self.assertEqual(result.status, "completed")
            return result.text

        class WorkerModel(Model):
            def __init__(self):
                super().__init__("offline-worker")
                self.calls = 0

            async def stream(self, request):
                self.calls += 1
                yield TextDelta(text="资料已整理。")
                yield Finish()

        planner_model, worker_model = OfflineModel("run_worker"), WorkerModel()
        planner = Agent("openmuse", model=planner_model, hooks=[Safety()], tools=[run_worker])
        worker = Agent("offline_worker", model=worker_model, hooks=[Safety()])
        async with Runner(agents=[planner, worker], data_dir=self.root / "sdk") as runner:
            session = await runner.new_session("openmuse")
            state.db.add_chat(session.id, self.user.id, "协作")
            async with asyncio.timeout(3):
                result = await session.send("整理资料")
            self.assertEqual(reservations, [True] * 16)
            self.assertEqual(result.error.code, "step_budget")
            self.assertEqual((planner_model.calls, worker_model.calls), (1, 1))

    async def test_browser_batch_preserves_normal_clicks_and_stops_at_form(self):
        from work_agent_sdk import ToolError
        from openmuse.browser_handoff import CoordinatedBrowserUse

        browser = SimpleNamespace(targets=AsyncMock(side_effect=[{"submits": False}, {"submits": True}]))
        ctx = SimpleNamespace(root_id="browser-test", call=SimpleNamespace(id="batch"),
                              resource=AsyncMock(return_value=browser))
        self.state.db.add_chat("browser-test", self.user.id, "审批")
        use = CoordinatedBrowserUse()
        await use._check_batch_submit(ctx, "left_click", {}, 1)
        with self.assertRaisesRegex(ToolError, "第 2 步"):
            await use._check_batch_submit(ctx, "left_click", {}, 2)
