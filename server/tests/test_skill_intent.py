import json
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

from work_agent_sdk import ToolError, UserMessage

from openmuse import agent
from openmuse.db import Database


def turn(text, chat="a", source="user", old=False):
    msg = UserMessage(turn_id="previous" if old else "now", text=text)
    return NS(root_id=chat, session_id=chat, turn_id="now", turn=NS(source=source),
              session=NS(history=AsyncMock(return_value=[msg])))


class SkillAuthorization(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.db = Database(Path(":memory:"))
        self.addCleanup(self.db.close)
        self.uid = self.db.create_user("skill@example.test", "测试", "unused").id
        for chat in ("a", "b"):
            self.db.add_chat(chat, self.uid, "test")
        self.enterContext(patch.object(agent, "app_state", return_value=NS(db=self.db)))

    async def write(self, ctx, reverse=True):
        steps = ["列时间", "列地点"]
        return await agent.learn_skill.function(ctx, "排练安排", "整理排练安排",
                                                steps[::-1] if reverse else steps)

    async def test_temporary_change_cannot_replace_reusable_workflow(self):
        await self.write(turn("请记住这个流程：排练安排，先列时间，再列地点"), False)
        for text in ("这次只改成先写地点再写时间，别保存，别改原来的技能。",
                     "保存为技能，这只是一个示例", "更新排练安排技能，限本次",
                     "这次先写地点", "保存为技能，但仅限这次", "请更新排练安排技能，但不要保存",
                     "请总结这段话：保存为技能", "例如：请记住这个流程", "照上次做",
                     "Save this as a skill, but don't save it", "Update this skill just this once"):
            with self.subTest(text=text), self.assertRaises(ToolError):
                await self.write(turn(text))
        query = turn("照排练安排来", "b")
        saved = json.loads(await agent.load_workflow_skill.function(query, "排练安排"))
        self.assertEqual(saved["steps"], ["列时间", "列地点"])
        self.assertEqual(self.db.skills(self.uid)[0]["revision"], 1)
        hint = agent.workflow_hint(self.db.skills(self.uid), "照排练安排来")
        self.assertLess(hint.index("列时间"), hint.index("列地点"))
        await self.write(turn("请更新「排练安排」技能：以后先写地点，再写时间。", "b"))
        self.assertEqual(self.db.skills(self.uid)[0]["revision"], 2)
        self.assertEqual(self.db.skills(self.uid)[0]["steps"], ["列地点", "列时间"])

    async def test_no_inherited_authority(self):
        child = turn("保存为技能")
        child.session_id = "child"
        for ctx in (turn("保存为技能", old=True), turn("保存为技能", source="schedule"),
                    child, turn("更新「另一项」技能"), turn("好")):
            with self.assertRaises(ToolError):
                await self.write(ctx)
        self.assertFalse(self.db.skills(self.uid))

    async def test_explicit_teaching(self):
        for text in ("请把刚才的流程保存为技能", "教你一项新技能：排练安排",
                     "保存为技能：未经确认不要发送", "Save this as a skill."):
            with self.subTest(text=text):
                await self.write(turn(text))
        self.assertEqual(self.db.skills(self.uid)[0]["revision"], 1)
