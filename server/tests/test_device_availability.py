import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from openmuse.api.device import get_device
from openmuse.db import User
from openmuse.state import AppState, set_app_state


class DeviceAvailabilityTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.user = User(3, "test@example.test", "Example", 1, {}, 1, None)
        self.manifest = {"online": True, "os": "linux", "home": "/home/demo",
                         "workspace": {"roots": [{"path": "/home/demo/work"}]},
                         "browser": True, "screen": False}
        self.nodes = SimpleNamespace(is_online=lambda name: True,
                                     status=AsyncMock(return_value={"user-3": self.manifest}))
        self.settings = SimpleNamespace(local=False, workspace_path="~/work/demo", device_location="paired")
        set_app_state(AppState(settings=self.settings, db=None, runner=SimpleNamespace(nodes=self.nodes)))
        self.addCleanup(set_app_state, None)

    async def test_workspace_is_checked_against_only_own_roots(self):
        result = await get_device(self.user)
        self.assertEqual(result["target"], "paired")
        self.assertEqual(result["capabilities"], {"workspace": True, "browser": True, "screen": False})
        self.settings.workspace_path = "~/work/../work-other"
        result = await get_device(self.user)
        self.assertFalse(result["capabilities"]["workspace"])
        self.assertTrue(result["capabilities"]["browser"])

    async def test_offline_paused_and_unpaired_never_advertise_capabilities(self):
        self.settings.device_location = "cloud"
        for change, reason in (({"online": False}, "offline"), ({"online": True, "paused": True}, "paused")):
            self.manifest.update(change)
            result = await get_device(self.user)
            self.assertEqual(result["connection"], reason)
            self.assertFalse(any(result["capabilities"].values()))
        self.manifest["paused"] = False
        self.nodes.status.return_value = {"user-4": self.manifest}
        self.assertEqual((await get_device(self.user))["connection"], "offline")
        from dataclasses import replace
        unpaired = await get_device(replace(self.user, device_paired_at=None))
        self.assertEqual(unpaired["connection"], "unpaired")
        self.assertFalse(any(unpaired["capabilities"].values()))

    async def test_local_source_uses_own_directory_and_respects_scoped_preferences(self):
        self.settings.local = True
        self.settings.device_location = "cloud"
        self.user.settings["scopes"] = {"personal": {"browser": False}}
        with patch("openmuse.nodes._local_status", return_value=self.manifest):
            result = await get_device(self.user)
        self.assertEqual(result["target"], "local")
        self.assertEqual(result["workspace"], "~/work/demo/user-3")
        self.assertFalse(result["capabilities"]["browser"])
        self.nodes.status.assert_not_awaited()
