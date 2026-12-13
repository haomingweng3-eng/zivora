import json
import unittest
from pathlib import Path

from openmuse import train_tools

FIXTURE = Path(__file__).parent / "fixtures" / "12306_left_ticket.json"


class TrainParseTest(unittest.TestCase):
    def test_real_12306_fixture_has_fares_and_sold_out_row(self):
        payload = json.loads(FIXTURE.read_text())
        result = train_tools.parse(
            payload, origin="上海虹桥", destination="北京南", date="2026-12-20",
            seat="二等座", adults=1, limit=60, dep_code="AOH", arr_code="VNP",
        )
        self.assertEqual(result["count"], 39)
        by_code = {row["code"]: row for row in result["rows"]}
        self.assertEqual(by_code["G532"]["price"], 576)
        self.assertEqual(by_code["G808"]["price"], 553)
        self.assertEqual(by_code["G600"]["available"], False)
        self.assertTrue(result["text"].startswith("2026 年 12 月 20 日（周日）上海虹桥到北京南共有 39 趟高铁"))
        self.assertIn("除了 G600 二等座已经售完", result["text"])
        self.assertIn("| G32 | 19:25 | 23:49 | 4小时24分 | ¥626 |", result["text"])

    def test_second_class_price_is_four_digits_not_five(self):
        row = "|".join(["secret", "预订", "5l0000G53201", "G532", "AOH", "VNP", "AOH", "VNP",
                        "06:31", "12:18", "05:47", "Y", "x", "20261220", "3", "H9", "01", "09",
                        "1", "0"] + [""] * 10 + ["有", "16", "5", "", "90M0O0W0", "9MOO", "0", "0", "",
                        "9187000005M096700016O057600021O057603000"])
        payload = {"data": {"result": [row]}}
        result = train_tools.parse(payload, origin="上海虹桥", destination="北京南",
                                   date="2026-12-20", dep_code="AOH", arr_code="VNP")
        self.assertEqual(result["rows"][0]["price"], 576)


class StationResolveTest(unittest.TestCase):
    def test_exact_station_wins_over_city_options(self):
        table = {"by_name": {"上海虹桥": "AOH", "上海": "SHH"},
                 "by_city": {"上海": [("上海", "SHH"), ("上海虹桥", "AOH")]}}
        original = train_tools._station_cache
        train_tools._station_cache = (float("inf"), table)
        try:
            self.assertEqual(train_tools.resolve("上海虹桥"), ("上海虹桥", "AOH"))
            self.assertEqual(train_tools.resolve("上海虹桥站"), ("上海虹桥", "AOH"))
            self.assertEqual(train_tools.resolve("上海"), ("上海", "SHH"))
        finally:
            train_tools._station_cache = original

    def test_ambiguous_city_reports_options(self):
        table = {"by_name": {}, "by_city": {"测试": [("测试北", "TST"), ("测试南", "TSN")]}}
        original = train_tools._station_cache
        train_tools._station_cache = (float("inf"), table)
        try:
            with self.assertRaises(ValueError) as raised:
                train_tools.resolve("测试")
            self.assertIn("测试北", str(raised.exception))
        finally:
            train_tools._station_cache = original


if __name__ == "__main__":
    unittest.main()
