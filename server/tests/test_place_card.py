import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
from openmuse import domestic_tools as places, ui

ANCHOR = {"properties": {"name": "测试站🚃", "city": "样例市"},
          "geometry": {"type": "Point", "coordinates": [120, 30]}}
NODE = {"type": "node", "id": 21, "lon": 120, "lat": 30.001,
        "tags": {"name": "示例食堂", "amenity": "restaurant"}}


async def lookup(ctx, nodes, anchor=ANCHOR, query="测试站附近餐厅"):
    def provider(request):
        if request.method == "GET":
            assert str(request.url).startswith(places.GEOCODER)
            assert request.url.params["q"] == "测试站"
            return httpx.Response(200, json={"features": [anchor]})
        assert str(request.url) == places.OVERPASS
        assert b"around%3A3000%2C30%2C120" in request.content
        assert (b"tourism~" if "景点" in query else b"amenity%3Drestaurant") in request.content
        if nodes is None:
            return httpx.Response(503)
        return httpx.Response(200, json={"elements": nodes})

    client = httpx.AsyncClient
    with patch.object(places.httpx, "AsyncClient", lambda **kw: client(transport=httpx.MockTransport(provider), **kw)):
        return await places.search_places.function(ctx, query, limit=2)


class NearbyTest(unittest.IsolatedAsyncioTestCase):
    async def test_desktop_list(self):
        ctx = SimpleNamespace(add_message=AsyncMock())
        another = {**NODE, "id": 22, "tags": {**NODE["tags"], "name": "示例餐馆",
                   "addr:street": "样例路", "addr:housenumber": "9", "cuisine": "noodle"}}
        facts = await lookup(ctx, [None, {**NODE, "lat": 31}, NODE, NODE, another, {**NODE, "id": 23}])
        msg = ui.Converter().message(ctx.add_message.await_args.args[0])
        self.assertEqual(msg["kind"], "openmuse.richcard")
        data = msg["data"]
        self.assertIn("OpenStreetMap", data["content"])
        self.assertEqual(data["cards"]["start"], len(data["content"][:-2].encode("utf-16-le")) // 2)
        card = data["cards"]["items"][0]["card"]
        self.assertEqual((card["kind"], card["layout"]), ("places", "list"))
        a, b = card["places"]
        self.assertEqual((a["name"], a["address"], a["note"]), ("示例食堂", "", ""))
        self.assertEqual(a["mapsUrl"], "https://www.openstreetmap.org/node/21")
        self.assertNotIn("rating", a)
        self.assertIn("示例餐馆 · 样例路 9 · noodle", facts)
        self.assertEqual(b["address"], "样例路 9")

    async def test_no_card_when_unverified(self):
        for nodes, anchor, query in [
            ([], ANCHOR, "测试站附近餐厅"), (None, ANCHOR, "测试站附近餐厅"),
            ([{**NODE, "tags": {}}, {**NODE, "lat": 91}, {**NODE, "lat": 32}], ANCHOR, "测试站附近餐厅"),
            ([NODE], {}, "测试站附近餐厅"), ([NODE], ANCHOR, "附近餐厅"),
        ]:
            ctx = SimpleNamespace(add_message=AsyncMock())
            with self.assertRaises(places.ToolError):
                await lookup(ctx, nodes, anchor, query)
            ctx.add_message.assert_not_awaited()

    async def test_named_tourism_nodes_with_source_and_resolved_anchor(self):
        ctx = SimpleNamespace(add_message=AsyncMock())
        museum = {**NODE, "id": 43, "tags": {"name": "Test Museum", "name:zh": "样例博物馆",
                                            "tourism": "museum", "addr:street": "新路"}}
        view = {**NODE, "id": 44, "tags": {"name": "观海台", "tourism": "viewpoint"}}
        facts = await lookup(ctx, [NODE, museum, museum, view], query="测试站附近景点")
        msg = ui.Converter().message(ctx.add_message.await_args.args[0])
        self.assertEqual(msg["kind"], "openmuse.richcard")
        self.assertIn("样例市 · 测试站🚃 周边 3 公里 · 景点 2 处", facts)
        self.assertIn("非排名，开放状态未核实", facts)
        self.assertNotIn("食堂", facts)
        a, b = msg["data"]["cards"]["items"][0]["card"]["places"]
        self.assertEqual((a["name"], a["address"], a["note"]), ("样例博物馆", "新路", "博物馆"))
        self.assertEqual(a["mapsUrl"], "https://www.openstreetmap.org/node/43")
        self.assertEqual(b["category"], {"kind": "place", "type": "viewpoint"})
        self.assertEqual(b["address"], "")
        self.assertEqual(b["attributions"], [{"name": "OpenStreetMap contributors"}])

    async def test_no_sights_when_missing_or_untrustworthy(self):
        sight = {**NODE, "tags": {"tourism": "attraction", "name": "样例"}}
        for nodes, anchor, query in [
            ([NODE, {**sight, "lat": 30.1}, {**NODE, "tags": {"tourism": "museum"}}], ANCHOR, "测试站附近景点"),
            (None, ANCHOR, "测试站附近景点"), ([], ANCHOR, "测试站附近景点"),
            ([sight], {}, "测试站附近景点"), ([sight], ANCHOR, "附近景点"),
        ]:
            ctx = SimpleNamespace(add_message=AsyncMock())
            with self.assertRaises(places.ToolError):
                await lookup(ctx, nodes, anchor, query)
            ctx.add_message.assert_not_awaited()
