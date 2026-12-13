import unittest
from unittest.mock import AsyncMock, patch
from types import SimpleNamespace

from openmuse import ui, weather_tools


def forecast():
    return {
        "timezone": "Asia/Tokyo",
        "current": {"temperature_2m": None, "weather_code": None, "is_day": 1},
        "daily": {
            "time": ["2026-12-13", "2026-12-14"], "weather_code": [3, 61],
            "temperature_2m_max": [12, 10], "temperature_2m_min": [7, 5],
            "precipitation_probability_max": [20, 80],
            "precipitation_sum": [0, 4], "snowfall_sum": [0, 0],
        },
        "hourly": {
            "time": ["2026-12-13T12:00", "2026-12-14T09:00"],
            "temperature_2m": [11, 8], "weather_code": [3, 61],
            "precipitation_probability": [20, 80], "is_day": [1, 1], "snowfall": [0, 0],
        },
    }


async def run_report(data, offset=0):
    ctx = SimpleNamespace(add_message=AsyncMock())
    with patch.object(weather_tools, "fetch", return_value=({"name": "东京"}, data)):
        text = await weather_tools.weather_report.function(ctx, "东京", offset)
    args = ctx.add_message.await_args
    return text, ui.Converter().message(args.args[0]) if args else None


class WeatherReportTest(unittest.IsolatedAsyncioTestCase):
    async def test_unavailable_current_readings_do_not_become_clear_or_freezing(self):
        for current in ({}, {"weather_code": 0, "temperature_2m": None},
                        {"weather_code": None, "temperature_2m": 9},
                        {"weather_code": 999, "temperature_2m": 9}):
            with self.subTest(current=current):
                text, msg = await run_report({**forecast(), "current": current})
                self.assertEqual(msg["kind"], "openmuse.weather_summary")
                self.assertNotIn("cards", msg["data"])
                for content in (text, msg["data"]["content"]):
                    self.assertIn("当前实况不完整", content)
                    self.assertIn("7–12°C", content)
                    self.assertIn("Open-Meteo", content)
                    self.assertNotIn("现在 0°C", content)
                    self.assertNotIn("晴", content)

    async def test_forecast_still_matches_requested_local_date(self):
        text, msg = await run_report(forecast(), 1)
        for content in (text, msg["data"]["content"]):
            self.assertIn("东京 2026-12-14", content)
            self.assertIn("小雨", content)
            self.assertIn("6–12时最高降水概率80%", content)
            self.assertNotIn("7–12°C", content)

    async def test_actual_zeroes_keep_the_native_card(self):
        data = forecast()
        data["current"].update(temperature_2m=0, weather_code=0, is_day=0)
        data["daily"]["temperature_2m_min"][0] = -1
        text, msg = await run_report(data)
        self.assertEqual(msg["kind"], "openmuse.richcard")
        self.assertIn("现在 0°C，晴", msg["data"]["content"])
        self.assertIn("现在 0°C，晴", text)
        weather = msg["data"]["cards"]["items"][0]["card"]["weather"]
        self.assertEqual(weather["attributionUrl"], "https://open-meteo.com/")
        self.assertEqual(weather["current"], {"conditionCode": "Clear", "temperatureC": 0, "daylight": False})
