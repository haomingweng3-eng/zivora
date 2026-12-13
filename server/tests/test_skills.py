import tempfile
import unittest
from pathlib import Path

from openmuse.db import Database


class SkillTest(unittest.TestCase):
    def test_revert_appends_revision_and_checks_account_and_version(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Database(Path(directory) / "openmuse.db")
            self.addCleanup(db.close)
            user = db.create_user("skills@example.test", "用户", "unused")
            other = db.create_user("other@example.test", "另一个", "unused")
            first = db.save_skill(user.id, "对照文档", "先读文档，再校对 CSV。", ["read", "verify"], reviewed=True)
            next_revision = db.save_skill(user.id, "对照文档", "核对两版。", ["compare", "verify"],
                                          skill_id=first["id"], expected=1)
            self.assertEqual(next_revision["revision"], 2)
            self.assertEqual(db.skill_revisions(other.id, first["id"]), [])
            with self.assertRaises(ValueError):
                db.revert_skill(user.id, first["id"], 1, expected=1)
            reverted = db.revert_skill(user.id, first["id"], 1, expected=2)
            self.assertEqual(reverted["revision"], 3)
            self.assertEqual(reverted["body"], first["body"])
            self.assertFalse(reverted["reviewed"])
            self.assertEqual([item["revision"] for item in db.skill_revisions(user.id, first["id"])], [3, 2, 1])
