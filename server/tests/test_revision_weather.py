import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from work_agent_sdk import ToolError, UserMessage
from openmuse import weather_tools
from openmuse.work_updates import LiveWorkUpdates


class RevisionWeatherTest(unittest.IsolatedAsyncioTestCase):
    async def test_background_update_recovers_original(self):
        item = SimpleNamespace(id="u1", source="user", from_user=True, message=UserMessage(text="改成明天"))
        queue = SimpleNamespace(list=AsyncMock(return_value=[item]), cancel=AsyncMock())
        session = SimpleNamespace(queue=queue, add_message=AsyncMock(),
                                  history=AsyncMock(return_value=[UserMessage(text="三人，不超过500元")]))
        request = SimpleNamespace(messages=[])
        await LiveWorkUpdates().before_model(SimpleNamespace(session=session, turn_id="t"), request)
        self.assertIn("三人，不超过500元", request.messages[0].text)
        self.assertIn("改成明天", request.messages[-1].text)

    async def test_missing_weather_is_not_zero(self):
        ctx = SimpleNamespace(add_message=AsyncMock())
        with patch.object(weather_tools, "fetch", AsyncMock(return_value=({}, {"current": {}}))):
            with self.assertRaisesRegex(ToolError, "实时天气数据缺失"):
                await weather_tools.weather_report.function(ctx, city="上海")
        ctx.add_message.assert_not_awaited()
        self.assertEqual(weather_tools.condition(0)[1], "晴")
