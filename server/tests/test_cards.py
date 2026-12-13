import unittest

from work_agent_sdk import PendingRequest

from openmuse import cards, ui


def request(**overrides):
    base = {"id": "req_1", "type": "Approval", "data": {}, "session_id": "chat_1", "agent": "openmuse"}
    return PendingRequest(**{**base, **overrides})


class CardTest(unittest.TestCase):
    def test_email_card_binds_literal_actions_and_readback(self):
        value = cards.email_draft(
            recipient="a@example.test", subject="周报", body="正文",
            attachments=["report.csv"], resource={"draft_id": "d1"},
        )
        self.assertEqual(value["type"], "email_draft")
        self.assertEqual(value["version"], cards.CARD_VERSION)
        self.assertEqual(value["status"], "needs_approval")
        self.assertTrue(value["id"].startswith("card_"))
        self.assertEqual(value["readback"], {"expect": "message_id", "verified": "receipt"})
        self.assertEqual(cards.action_for(value, "send")["answer"], {"approved": True})
        self.assertEqual(cards.action_for(value, "放弃")["answer"]["approved"], False)
        self.assertIs(cards.validate(value), value)

    def test_widget_projection_carries_structured_card(self):
        value = cards.calendar_import(
            event={"title": "评审", "start": "2026-12-11T10:00:00+08:00", "timezone": "Asia/Shanghai"},
            conflicts=["12:00 已有会"], resource={"event_id": "e1"},
        )
        widget = cards.widget(value)
        self.assertEqual(widget["prompt"], "导入日程")
        self.assertEqual([option["value"] for option in widget["options"]], ["import", "decline"])
        self.assertIn("开始时间", widget["helpText"])
        self.assertIs(widget["card"], value)

    def test_file_preview_marks_delivery_and_formats_size(self):
        value = cards.file_preview(
            artifact_id="a1", name="report.csv", mime="text/csv", size=2048,
            url="/api/uploads/a1",
        )
        self.assertEqual(value["status"], "delivered")
        sizes = {field["key"]: field["value"] for field in value["fields"]}
        self.assertEqual(sizes["size"], "2.0 KB")
        self.assertEqual(value["resource"]["artifact_id"], "a1")

    def test_takeover_card_actions_are_boolean_answers(self):
        value = cards.computer_takeover(reason="需要登录", url="https://example.test/login")
        self.assertEqual([action["answer"] for action in value["actions"]],
                         [{"done": True}, {"done": False}])
        self.assertEqual(value["readback"]["expect"], "continued_turn")

    def test_unknown_or_incomplete_cards_are_rejected(self):
        with self.assertRaises(ValueError):
            cards.card("unknown", title="x", summary="x", fields=[{"key": "a", "label": "A", "value": "1"}],
                       actions=[{"id": "ok", "label": "OK", "answer": {}}])
        with self.assertRaises(ValueError):
            cards.card("email_draft", title="x", summary="x", fields=[], actions=[])
        broken = {"type": "email_draft", "fields": [{"key": "a"}], "actions": [{"id": "send", "label": "发送"}]}
        with self.assertRaises(ValueError):
            cards.validate(broken)

    def test_from_request_only_accepts_known_card_envelope(self):
        value = cards.email_draft(recipient="a@example.test", subject="s", body="b",
                                  attachments=[], resource={})
        self.assertIs(cards.from_request({"card": value}), value)
        self.assertIsNone(cards.from_request({"card": {"type": "nope"}}))
        self.assertIsNone(cards.from_request({"widget": value}))


class RequestBindingTest(unittest.TestCase):
    def test_approval_request_exposes_card_and_widget(self):
        value = cards.email_draft(recipient="a@example.test", subject="s", body="b",
                                  attachments=[], resource={})
        item = ui.request(request(data={"title": "发送邮件", "card": value}))
        self.assertEqual(item["card"], value)
        self.assertEqual(item["widget"]["card"], value)
        self.assertEqual(item["widget"]["options"][0]["value"], "send")
        self.assertEqual(item["widget"]["options"][1]["value"], "discard")

    def test_takeover_request_synthesizes_a_bound_card(self):
        item = ui.request(request(type="Takeover", data={"reason": "登录", "target": "browser",
                                                         "url": "https://example.test"}))
        self.assertEqual(item["card"]["type"], "computer_takeover")
        self.assertEqual(item["widget"]["card"], item["card"])
        self.assertEqual(item["widget"]["options"][0], {"label": "已完成接管", "value": "done"})

    def test_plain_ask_user_request_stays_unstructured(self):
        item = ui.request(request(type="AskUser", data={"question": "选哪一个？", "options": ["A", "B"]}))
        self.assertNotIn("card", item)
        self.assertNotIn("widget", item)


if __name__ == "__main__":
    unittest.main()
