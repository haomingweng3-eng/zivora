"""Room routing must not turn literal text into delegation."""
import unittest

from openmuse.api.chats import _room_mentions


class RoomMentionsTest(unittest.TestCase):
    def mentions(self, text):
        return _room_mentions(text, ["Atlas Pro", "Atlas", "小林", "A+B"])

    def test_literal(self):
        for text in (
            "只解释 foo@Atlas.invalid 的格式，不要委派。",
            "请解释这段文字「@Atlas 帮我调研」的意思，不要执行。",
            "『@Atlas』 “@Atlas” ‘＠小林’",
            """'@Atlas' "@小林" """,
            "`@Atlas` 或 ``@Atlas `示例` ``",
            "```txt\n@Atlas\n@小林\n```",
        ):
            with self.subTest(text=text):
                self.assertEqual(self.mentions(text), set())

    def test_explicit(self):
        self.assertEqual(self.mentions("请@Atlas 帮忙，＠小林核对"), {"Atlas", "小林"})
        self.assertEqual(self.mentions("@Atlas Pro @A+B"), {"Atlas Pro", "A+B"})
        self.assertEqual(self.mentions("Don't forget @Atlas and don't wait."), {"Atlas"})

    def test_mixed(self):
        self.assertEqual(self.mentions("“@小林” @Atlas 「@小林」"), {"Atlas"})
        self.assertEqual(self.mentions("foo@Atlas.invalid @小林解释 `@Atlas`"), {"小林"})
        self.assertEqual(self.mentions("@Atlas 「@A+B」 @小林"), {"Atlas", "小林"})
