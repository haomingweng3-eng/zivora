"""Only an authorized saved draft may bypass the ordinary message-data limit."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

from work_agent_sdk import CustomMessage
from work_agent_sdk.events import MessageCompleted, MessageUpdated

from openmuse import email_tools, ui
from openmuse.db import Database
from openmuse.state import AppState, set_app_state


class DraftVisibilityTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Database(Path(tmp.name) / "draft.db")
        self.addCleanup(self.db.close)
        self.user = self.db.create_user("one@example.test", "One", "unused")
        self.chat = self.db.add_chat("source", self.user.id, "Source")
        set_app_state(AppState(SimpleNamespace(), self.db))
        self.addCleanup(set_app_state, None)
        self.ctx = SimpleNamespace(root_id=self.chat.id, add_message=AsyncMock())
        self.body = "中文测试\n" * 1000
        await email_tools.draft_email.function(
            self.ctx, to=["one@example.test"], cc=["team@example.test"], bcc=["private@example.test"],
            subject="离线活动草稿", body=self.body,
        )
        self.msg = self.ctx.add_message.call_args.args[0]

    def converter(self, user=None, chat=None):
        return ui.Converter(draft_for=lambda mid: self.db.visible_draft(
            user or self.user.id, chat or self.chat.id, mid,
        ))

    async def test_saved_body_survives_delivery_revision_and_replay(self):
        converter = self.converter()
        frame, = converter.events(MessageCompleted(message=self.msg))
        first = frame["message"]["data"]
        self.assertEqual(first["draft"], self.msg.data["draft"])
        self.assertEqual(first["environment"], self.msg.data["environment"])
        revised = '\n"\\新稿' * 4000
        self.assertEqual(len(revised), 20_000)
        await email_tools.revise_email.function(self.ctx, self.msg.id, body=revised)
        second = self.ctx.add_message.call_args.args[0]
        self.assertNotEqual(self.msg.id, second.id)
        self.assertEqual(self.converter().message(second)["data"]["draft"]["body"], revised)
        self.assertEqual(first["groupId"], self.converter().message(second)["data"]["groupId"])
        self.db.set_draft_status(self.msg.id, self.user.id, "discarded")
        patch, = converter.events(MessageUpdated(message_id=self.msg.id, changes={"data": self.msg.data}))
        closed = patch["changes"]["data"]
        self.assertEqual(closed["status"], "discarded")
        self.assertEqual(closed["draft"]["body"], self.body)
        self.assertEqual(self.converter().message(self.msg)["data"], closed)
        self.assertEqual(self.converter().message(second)["data"]["status"], "editable")

    async def test_wrong_user_other_chat_hidden_and_unknown_draft_are_not_projected(self):
        other = self.db.create_user("two@example.test", "Two", "unused")
        sibling = self.db.add_chat("other", self.user.id, "Other")
        hidden = self.db.add_chat("hidden", self.user.id, "Hidden", hidden=True)
        self.ctx.root_id = hidden.id
        await email_tools.draft_email.function(self.ctx, to=["one@example.test"], subject="Private", body=self.body)
        private = self.ctx.add_message.call_args.args[0]
        for converter, message in (
            (self.converter(user=other.id), self.msg), (self.converter(chat=sibling.id), self.msg),
            (self.converter(chat=hidden.id), private), (ui.Converter(), self.msg),
            (self.converter(), self.msg.model_copy(update={"display": False})),
            (self.converter(), self.msg.model_copy(update={"id": "draft_missing"})),
        ):
            self.assertIsNone(converter.message(message))
            self.assertEqual(converter.events(MessageUpdated(
                message_id=message.id, changes={"data": message.data},
            )), [])
        orphan = MessageUpdated(message_id=self.msg.id, changes={"data": self.msg.data})
        self.assertEqual(self.converter(chat=sibling.id).events(orphan), [])

    async def test_metadata_projection_and_generic_limits_remain_bounded(self):
        converter = self.converter()
        row = self.db.draft(self.msg.id, self.user.id)
        draft = {**row["draft"], "extra": "not for the card"}
        self.db.update_draft(self.msg.id, self.user.id, draft)
        view = converter.message(self.msg)
        self.assertNotIn("extra", view["data"]["draft"])
        self.assertNotIn("user_id", view["data"])
        other = CustomMessage("unrelated", data={"body": self.body})
        clipped = converter.message(other)["data"]
        self.assertEqual(set(clipped), {"truncated"})
        self.assertEqual(len(clipped["truncated"]), ui.MAX_DATA)
        self.db.update_draft(self.msg.id, self.user.id, {**draft, "body": "x" * 20_001})
        self.assertIsNone(self.converter().message(self.msg))
        self.db.update_draft(self.msg.id, self.user.id, {**draft, "to": ["x" * 4100 + "@example.test"]})
        self.assertIsNone(self.converter().message(self.msg))
