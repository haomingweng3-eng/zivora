"""Verify pre-model routing, not the quality of a scripted answer."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from work_agent_sdk import Agent, Runner, ScheduleService
from work_agent_sdk.models.base import Finish, Model, TextDelta

from openmuse.agent import Safety
from openmuse.db import Database
from openmuse.state import AppState, set_app_state


class InputRecorder(Model):
    def __init__(self):
        super().__init__("offline")
        self.turns = []

    async def stream(self, request):
        self.turns.append([m.text for m in request.messages if m.role == "user"])
        yield TextDelta(text="normal route")
        yield Finish()


class WatchRoutingTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        db = Database(root / "state.db")
        self.addCleanup(db.close)
        state = AppState(SimpleNamespace(data_dir=root, timezone="Asia/Shanghai"), db)
        set_app_state(state)
        self.addCleanup(set_app_state, None)
        state.browser_handoff.observe_plan = AsyncMock()
        self.enterContext(patch("openmuse.agent.policy.verdict",
                                new=AsyncMock(return_value=("allow", "", "offline"))))
        self.read_page = self.enterContext(patch("openmuse.routine_watch.read_page",
                                                 new=AsyncMock(return_value={"text": "fixture"})))
        self.owner = db.create_user("routing@example.test", "Test", "unused")
        self.model = InputRecorder()
        self.schedules = ScheduleService()
        agent = Agent("openmuse", model=self.model, hooks=[Safety()])
        self.runner = await self.enterAsyncContext(
            Runner(agents=[agent], services=[self.schedules], data_dir=root / "sdk")
        )
        state.runner = self.runner
        self.db = db

    async def chat(self):
        session = await self.runner.new_session()
        self.db.add_chat(session.id, self.owner.id, "静态回归")
        return session

    async def expect_normal(self, session, text):
        count = len(self.model.turns)
        outcome = await session.send(text)
        self.assertEqual(outcome.status, "completed")
        self.assertEqual(len(await self.schedules.list(session.id)), 0)
        self.assertEqual(len(self.model.turns), count + 1)
        self.assertIn(text, self.model.turns[-1])
        self.read_page.assert_not_awaited()

    async def test_general_work_and_constraints_reach_the_normal_route(self):
        for text in (
            "帮我持续跟进这个文档，只改手头的副本。",
            "盯着这个项目，先告诉我卡在哪里。",
            "持续关注这个版本。Keep the review offline.",
            "Please keep following the local draft; do not set up a monitor.",
            "持续跟进当前批次，参考 https://example.test/draft ，不要联网。",
            "持续关注 https://example.test/releases ，do not schedule a recurring job.",
            "持续关注 https://example.test/a 和 https://example.test/b",
        ):
            with self.subTest(text=text):
                await self.expect_normal(await self.chat(), text)

    async def test_never_mine_history_for_an_unrelated_url(self):
        first = await self.chat()
        await self.expect_normal(first, "这是参考网页 https://example.test/intro")
        await self.expect_normal(first, "持续跟进这个项目，只核对本地材料。")

    async def test_intervening_task_or_ambiguous_source_breaks_the_reference(self):
        first = await self.chat()
        await self.expect_normal(first, "这是公告 https://example.test/old")
        await self.expect_normal(first, "换个话题，我们先处理附件。")
        await self.expect_normal(first, "帮我持续关注这个公告")
        second = await self.chat()
        await self.expect_normal(second, "二选一 https://example.test/one 或 https://example.test/two")
        await self.expect_normal(second, "持续关注刚才的页面")

    async def test_clear_direct_url_and_explicit_adjacent_reference_still_work(self):
        first = await self.chat()
        await first.send("持续关注 https://example.test/changes ，出现「已发布」再提醒")
        job, = await self.schedules.list(first.id)
        self.assertIn("https://example.test/changes", job.prompt)
        self.assertIn("已发布", job.prompt)
        self.assertEqual(self.model.turns, [])
        second = await self.chat()
        await second.send("这个是公告 https://example.test/notice")
        for _ in range(2):
            await second.send("帮我持续关注这个公告，事项「场馆更新」，出现「开放预约」再提醒")
        job, = await self.schedules.list(second.id)
        self.assertIn("https://example.test/notice", job.prompt)
        self.assertIn("开放预约", job.prompt)
        self.assertEqual(len(self.model.turns), 1)

