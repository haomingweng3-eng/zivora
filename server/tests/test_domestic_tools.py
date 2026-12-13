import unittest
from unittest.mock import patch

from openmuse import domestic_tools


class DomesticToolsTest(unittest.TestCase):
    def test_amap_links_use_wgs84_and_real_coordinates(self):
        start = {"name": "上海虹桥站", "lat": 31.196, "lon": 121.316}
        end = {"name": "外滩", "lat": 31.235, "lon": 121.487}
        nav = domestic_tools._amap_nav(start, end, "car")
        taxi = domestic_tools._amap_taxi(start, end)
        self.assertIn("coordinate=wgs84", nav)
        self.assertIn("121.316%2C31.196", nav)
        self.assertIn("uri.amap.com/taxi", taxi)
        self.assertIn("callnative=0", taxi)

    def test_train_handoff_uses_official_12306_url(self):
        async def run():
            with patch.object(domestic_tools.train_tools, "resolve", side_effect=lambda name: {
                "上海虹桥": ("上海虹桥", "AOH"), "北京南": ("北京南", "VNP"),
            }[name]):
                return await domestic_tools.booking_links.function(
                    None, "train", "上海虹桥", "北京南", "2026-12-20",
                )
        import asyncio
        text = asyncio.run(run())
        self.assertIn("kyfw.12306.cn/otn/leftTicket/init", text)
        self.assertIn("AOH", text)
        self.assertIn("VNP", text)
        self.assertIn("2026-12-20", text)

    def test_meituan_and_hotel_handoffs_are_official(self):
        import asyncio
        meituan = asyncio.run(domestic_tools.booking_links.function(
            None, "meituan", city="上海", keyword="火锅",
        ))
        self.assertIn("meituan.com/s/", meituan)
        hotel = asyncio.run(domestic_tools.booking_links.function(
            None, "hotel", destination="上海", date="2026-12-20", city="上海",
        ))
        self.assertIn("trip.com/hotels/list", hotel)


if __name__ == "__main__":
    unittest.main()
