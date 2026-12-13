import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from work_agent_sdk import ToolError

from openmuse.config import load_settings
from openmuse.db import Database
from openmuse.resources import session_resources


class BotWorkspaceTest(unittest.IsolatedAsyncioTestCase):
    def test_workspaces_and_browser_profiles_follow_bot_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Database(Path(directory) / "db.sqlite")
            self.addCleanup(db.close)
            user = db.create_user("bot@example.test", "测试", "unused")
            settings = load_settings()
            one = session_resources(user, settings, "bot_one")
            again = session_resources(user, settings, "bot_one")
            two = session_resources(user, settings, "bot_two")
            self.assertEqual(one["workspace"].path, again["workspace"].path)
            self.assertEqual(one["browser"].profile, again["browser"].profile)
            self.assertNotEqual(one["workspace"].path, two["workspace"].path)
            self.assertNotEqual(one["browser"].profile, two["browser"].profile)
            self.assertEqual(one["browser"].download_dir, one["workspace"].path + "/downloads")

    async def test_local_file_reads_only_after_approval(self):
        from openmuse.local_files import read_mac_file

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory).resolve() / "meeting.txt"
            path.write_text("确认后才可见", encoding="utf-8")
            ctx = SimpleNamespace(session_id="chat", root_id="chat", turn=SimpleNamespace(source="user"))
            user = SimpleNamespace(id=1)
            with patch("openmuse.agent.user_of", new=AsyncMock(return_value=user)), patch(
                "openmuse.local_files.sys.platform", "darwin"
            ), patch("openmuse.local_files.bound_approval", new_callable=AsyncMock) as approve:
                approve.return_value = SimpleNamespace(approved=False)
                with patch("openmuse.local_files._read_file") as read:
                    with self.assertRaises(ToolError):
                        await read_mac_file.function(ctx, str(path))
                    read.assert_not_called()
                approve.return_value = SimpleNamespace(approved=True)
                self.assertEqual(await read_mac_file.function(ctx, str(path)), "确认后才可见")
                self.assertEqual(approve.await_args.kwargs["detail"]["文件"], str(path))
