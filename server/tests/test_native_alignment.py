import unittest

from work_agent_sdk import CustomMessage

from openmuse import native_cards, ui


class NativeCardAlignmentTest(unittest.TestCase):
    def flight_offer(self, logo="https://pics.avs.io/200/200/KN.png"):
        return {"airline": "中国联合航空", "airline_code": "KN", "price": 512, "label": "直飞",
                "airline_logo": logo,
                "legs": [{"from_code": "SHA", "from_airport": "虹桥", "from_city": "上海",
                          "to_code": "BJS", "to_airport": "大兴", "to_city": "北京",
                          "airline": "中国联合航空", "airline_code": "KN", "flight_number": "KN5978",
                          "depart": "2026-12-20T08:30", "arrive": "2026-12-20T11:00",
                          "duration_min": 150, "aircraft": "A320"}]}

    def test_flight_card_carries_real_logo_and_verified_price(self):
        card = native_cards.flights(summary="上海到北京", offers=[self.flight_offer()])
        offer = card["cards"]["items"][0]["card"]["offers"][0]
        segment = offer["journeys"][0]["segments"][0]
        self.assertEqual(segment["marketing"]["logoUrl"], "https://pics.avs.io/200/200/KN.png")
        self.assertEqual(offer["price"]["total"], {"minor": 51200, "currency": "CNY"})
        self.assertEqual(offer["bookability"], "handoff")

    def test_weather_card_keeps_celsius_and_hourly_series(self):
        card = native_cards.weather(
            summary="上海天气", location="上海", date_day="2026-12-11",
            condition="Cloudy", temperature_c=7,
            days=[{"date": "2026-12-11", "condition": "Cloudy", "max_c": 9, "min_c": 4}],
            hours=[{"start_ms": 1796943600000, "condition": "Cloudy", "temperature_c": 6.8}],
        )
        weather = card["cards"]["items"][0]["card"]["weather"]
        self.assertEqual(weather["temperatureScale"], "celsius")
        self.assertEqual(weather["hours"][0]["temperatureC"], 6.8)

    def test_email_draft_custom_message_reaches_renderer(self):
        message = CustomMessage("openmuse.email_draft", id="draft_1", data={
            "draft": {"from": "a@orca.test", "to": ["b@example.com"], "subject": "s", "body": "b"},
            "groupId": "g1", "status": "editable",
        }, for_model="draft")
        self.assertIsNone(ui.Converter().message(message))  # no authorized record
        saved = {message.id: {"draft": message.data["draft"], "group_id": "g1", "status": "editable"}}
        item = ui.Converter(draft_for=saved.get).message(message)
        self.assertEqual(item["kind"], "openmuse.email_draft")
        self.assertEqual(item["data"]["draft"]["to"], ["b@example.com"])

    def test_coordinator_report_keeps_author_for_group_style_label(self):
        message = CustomMessage("openmuse.coordinator_report", id="report_1", data={
            "bot": "机票真数据", "summary": "上海明天阴，10-12℃。", "files": [],
        })
        item = ui.Converter().message(message)
        self.assertTrue(item["proactive"])
        self.assertEqual(item["author"], "机票真数据")
        self.assertIn("上海明天阴", item["text"])


if __name__ == "__main__":
    unittest.main()
