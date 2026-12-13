"""Real China-facing handoff tools: map routing plus booking/search deep links.

No scraping of logged-in pages and no invented fares. Map geometry comes from
OpenStreetMap Nominatim + OSRM (public, keyless). Booking/search links point at
the real 12306, Trip.com, Amap and Meituan surfaces so the user can finish the
flow in the official app; the agent stops before confirmation or payment.
"""
from __future__ import annotations

import datetime
import json
import math
import urllib.parse
from typing import Annotated, Any

import httpx
from pydantic import Field
from work_agent_sdk import CustomMessage, ToolError, tool

from openmuse import cards, native_cards, train_tools

UA = "Orca-WorkAgent/1.0 (local demo; contact: local)"
GEOCODER = "https://photon.komoot.io/api/"
OSRM = "https://router.project-osrm.org/route/v1"
OVERPASS = "https://overpass-api.de/api/interpreter"


def _geocode_variants(place: str) -> list[str]:
    """「上海虹桥火车站」这类带后缀的地名，免费地理编码容易只匹配到「上海火车站」。
    依次尝试：原名 → 去掉「火车站/高铁站/站」→ 常见简称。"""
    variants = [place]
    if "火车站" in place:
        variants.append(place.replace("火车站", "站"))
    for suffix in ("火车站", "高铁站", "地铁站", "站"):
        if place.endswith(suffix) and len(place) > len(suffix):
            variants.append(place[: -len(suffix)])
    for short, full in (("虹桥站", "虹桥"), ("上海站", "上海火车站")):
        if short in place:
            variants.append(place.replace(short, full))
    seen = []
    for item in variants:
        if item.strip() and item not in seen:
            seen.append(item.strip())
    return seen


async def _geocode(place: str) -> dict[str, Any]:
    features: list[dict[str, Any]] = []
    city = place[:2] if len(place) >= 2 else ""
    tokens = [token for token in (place[-6:], place[:4], place) if token]

    def score(feature: dict[str, Any]) -> int:
        props = feature.get("properties") or {}
        name = f"{props.get('name') or ''}{props.get('street') or ''}"
        city_text = f"{props.get('city') or ''}{props.get('state') or ''}{props.get('county') or ''}"
        bonus = 2 if city and (city in city_text or city in name) else 0
        # 站名匹配加分：查询里有「火车站/站」时，名字带「站」的优先
        station = 2 if ("站" in place and "站" in name) else 0
        return bonus + station + sum(1 for token in tokens if token and token in name)

    async with httpx.AsyncClient(timeout=20, trust_env=False, headers={"User-Agent": UA}) as client:
        for variant in _geocode_variants(place):
            try:
                response = await client.get(GEOCODER, params={"q": variant, "limit": 3})
                response.raise_for_status()
                payload = response.json()
            except Exception:
                continue
            features.extend(payload.get("features") or [])
    if features:
        features.sort(key=score, reverse=True)
    if not features:
        raise ToolError(f"地图没有找到这个地点：{place}", code="place_not_found")
    feature = features[0]
    coordinates = feature.get("geometry", {}).get("coordinates") or []
    if len(coordinates) != 2:
        raise ToolError(f"地图没有返回坐标：{place}", code="place_not_found")
    props = feature.get("properties") or {}
    label = " ".join(part for part in (props.get("name"), props.get("city"), props.get("state")) if part)
    return {"name": label or place, "lat": float(coordinates[1]), "lon": float(coordinates[0])}


def _amap_nav(origin: dict[str, Any], destination: dict[str, Any], mode: str) -> str:
    return ("https://uri.amap.com/navigation?"
            + urllib.parse.urlencode({
                "from": f"{origin['lon']},{origin['lat']},{origin['name']}",
                "to": f"{destination['lon']},{destination['lat']},{destination['name']}",
                "mode": mode, "policy": "1", "src": "orca", "coordinate": "wgs84", "callnative": "0",
            }))


def _amap_taxi(origin: dict[str, Any], destination: dict[str, Any]) -> str:
    return ("https://uri.amap.com/taxi?"
            + urllib.parse.urlencode({
                "from": f"{origin['lon']},{origin['lat']},{origin['name']}",
                "to": f"{destination['lon']},{destination['lat']},{destination['name']}",
                "src": "orca", "coordinate": "wgs84", "callnative": "0",
            }))


@tool(
    description=(
        "Look up a real road route between two places and return the distance, duration and "
        "official Amap navigation / taxi deep links. Use it for 地图/路线/打车 questions. "
        "It never invents a fare and never places a ride; the user confirms in the real app."
    ),
)
async def map_route(
    ctx,
    origin: Annotated[str, Field(description="Start place, e.g. 上海虹桥火车站")],
    destination: Annotated[str, Field(description="End place, e.g. 上海外滩")],
    mode: Annotated[str, Field(description="driving, walking or cycling")] = "driving",
) -> str:
    if mode not in ("driving", "walking", "cycling"):
        raise ToolError("mode 只支持 driving/walking/cycling", code="bad_mode")
    start = await _geocode(origin)
    end = await _geocode(destination)
    async with httpx.AsyncClient(timeout=25, trust_env=False, headers={"User-Agent": UA}) as client:
        response = await client.get(
            f"{OSRM}/{mode}/{start['lon']},{start['lat']};{end['lon']},{end['lat']}",
            params={"overview": "false", "steps": "false"},
        )
        response.raise_for_status()
        payload = response.json()
    routes = payload.get("routes") or []
    if not routes:
        raise ToolError("地图服务没有返回路线", code="route_not_found")
    route = routes[0]
    km = round(route["distance"] / 1000, 1)
    minutes = round(route["duration"] / 60)
    label = {"driving": "驾车", "walking": "步行", "cycling": "骑行"}[mode]
    text = (f"{start['name']} → {end['name']}，{label}约 {km} 公里、{minutes} 分钟。"
            f"路网数据来自 OpenStreetMap/OSRM。\n\n"
            f"- 高德导航：{_amap_nav(start, end, 'car' if mode == 'driving' else 'walk' if mode == 'walking' else 'ride')}\n"
            f"- 高德打车（真实叫车页，价格以 App 为准）：{_amap_taxi(start, end)}")
    return text


@tool(
    description=(
        "Return real handoff links for trains, flights, hotels, Meituan food/shops and Amap taxi. "
        "Use it when the user wants to continue to the official confirmation page. The agent must "
        "not claim a booking or payment happened; the user completes it in the real app."
    ),
)
async def booking_links(
    ctx,
    kind: Annotated[str, Field(description="train, flight, hotel, meituan or taxi")],
    origin: Annotated[str, Field(description="Origin city/station or search keyword")] = "",
    destination: Annotated[str, Field(description="Destination city/station")] = "",
    date: Annotated[str, Field(description="YYYY-MM-DD, if applicable")] = "",
    city: Annotated[str, Field(description="City for Meituan search")] = "上海",
    keyword: Annotated[str, Field(description="Meituan search keyword, e.g. 火锅")] = "",
    passengers: Annotated[int, Field(description="出行人数（机票 quantity / 酒店入住人数）")] = 1,
) -> str:
    kind = kind.strip().lower()
    if kind == "train":
        dep_name, dep_code = train_tools.resolve(origin)
        arr_name, arr_code = train_tools.resolve(destination)
        url = ("https://kyfw.12306.cn/otn/leftTicket/init?linktypeid=dc"
               f"&fs={urllib.parse.quote(dep_name)},{dep_code}&ts={urllib.parse.quote(arr_name)},{arr_code}"
               f"&date={date}&flag=N,N,Y")
        return f"12306 官方车票查询页（需登录后确认订单）：{url}"
    if kind == "flight":
        people = max(1, int(passengers or 1))
        url = ("https://www.trip.com/flights/showfarefirst?"
               + urllib.parse.urlencode({"dcity": origin.lower(), "acity": destination.lower(),
                                         "ddate": date, "triptype": "ow", "class": "y",
                                         "quantity": people, "curr": "CNY", "locale": "zh-CN"}))
        return f"Trip.com 官方航班确认页（{people} 人，价格和舱位以页面为准）：{url}"
    if kind == "hotel":
        people = max(1, int(passengers or 1))
        checkin = date or datetime.date.today().isoformat()
        try:
            checkout = (datetime.date.fromisoformat(checkin) + datetime.timedelta(days=1)).isoformat()
        except ValueError:
            checkout = checkin
        url = ("https://www.trip.com/hotels/list?"
               + urllib.parse.urlencode({"city": city or destination, "checkin": checkin,
                                         "checkout": checkout, "adult": people,
                                         "locale": "zh-CN", "curr": "CNY"}))
        return f"Trip.com 官方酒店确认页（{people} 人，{checkin} 入住，房态和价格以页面为准）：{url}"
    if kind == "meituan":
        # 美团的城市站是拼音子域（sh.meituan.com），中文直接拼子域会变成 xn-- 乱码，
        # 所以这里只给全国站 + 搜索词，城市在页面里选。
        q = urllib.parse.quote(keyword or "美食")
        return (f"美团搜索「{keyword or '美食'}」：https://www.meituan.com/s/{q}/\n"
                f"美团首页（进去后把城市切到「{city or '本地'}」再搜）：https://www.meituan.com/")
    if kind == "taxi":
        start = await _geocode(origin)
        end = await _geocode(destination)
        return f"高德打车真实叫车页（价格以 App 为准）：{_amap_taxi(start, end)}"
    raise ToolError("kind 只支持 train/flight/hotel/meituan/taxi", code="bad_kind")


INTENT_WORDS = {
    "景点": "attraction", "景区": "attraction", "好玩": "attraction", "打卡": "attraction",
    "美食": "food", "餐厅": "food", "吃饭": "food", "饭店": "food", "吃": "food", "小吃": "food",
    "商场": "mall", "购物": "mall", "逛街": "mall",
}
FILLER_WORDS = ["附近", "周边", "推荐", "有什么", "哪里", "好吃", "值得", "去", "的", "吧", "呢", "？", "?", "，", ","]


def _detect_intent(query: str) -> str | None:
    for word, intent in INTENT_WORDS.items():
        if word in query:
            return intent
    return None


CUT_WORDS = ["附近", "周边", "好玩的", "好吃的", "推荐", "有什么", "哪里", "值得", "景点", "餐厅",
             "美食", "吃饭", "商场", "购物", "逛街", "好玩", "好吃"]


def _base_place(query: str) -> str:
    """「上海迪士尼附近有什么好吃的」→「上海迪士尼」：在第一个意图词处截断。"""
    text = query.strip()
    cut = len(text)
    for word in CUT_WORDS + list(INTENT_WORDS):
        index = text.find(word)
        if 0 <= index < cut:
            cut = index
    base = text[:cut].strip()
    for mark in ("，", ",", "。", "？", "?", "！", "!", " "):
        base = base.replace(mark, " ")
    return " ".join(base.split()).strip() or query


def _valid_point(lon: Any, lat: Any) -> bool:
    return (type(lon) in (int, float) and -180 <= lon <= 180
            and type(lat) in (int, float) and -90 <= lat <= 90)


def _label(value: Any) -> str:
    return " ".join(value.split())[:120] if isinstance(value, str) else ""


_SIGHTS = {"attraction": "景点", "museum": "博物馆", "viewpoint": "观景点",
           "theme_park": "主题公园", "zoo": "动物园"}


async def _overpass_near(lat: float, lon: float, limit: int, *, sights: bool) -> list[dict[str, Any]]:
    selector = 'tourism~"^(' + "|".join(_SIGHTS) + ')$"' if sights else "amenity=restaurant"
    query = f'[out:json][timeout:20];node(around:3000,{lat},{lon})[{selector}];out 40;'
    async with httpx.AsyncClient(timeout=25, trust_env=False, headers={"User-Agent": UA}) as client:
        response = await client.post(OVERPASS, data={"data": query})
        response.raise_for_status()
        payload = response.json()
    if not isinstance(payload, dict) or payload.get("remark") or not isinstance(payload.get("elements"), list):
        return []
    items = []
    seen = set()
    for node in payload["elements"]:
        if not isinstance(node, dict) or node.get("type") != "node":
            continue
        tags, key = node.get("tags"), node.get("id")
        if not isinstance(tags, dict):
            continue
        subtype = tags.get("tourism" if sights else "amenity")
        if not isinstance(subtype, str) or (subtype not in _SIGHTS if sights else subtype != "restaurant"):
            continue
        name = _label(tags.get("name:zh")) or _label(tags.get("name"))
        x, y = node.get("lon"), node.get("lat")
        if not name or type(key) is not int or key <= 0 or key in seen or not _valid_point(x, y):
            continue
        # Discard out-of-area nodes even in a malformed provider response.
        h = (math.sin(math.radians(y - lat) / 2) ** 2 + math.cos(math.radians(lat))
             * math.cos(math.radians(y)) * math.sin(math.radians(x - lon) / 2) ** 2)
        if h > math.sin(3000 / (2 * 6371000)) ** 2:
            continue
        seen.add(key)
        street = _label(tags.get("addr:street"))
        address = " ".join(filter(None, (street, _label(tags.get("addr:housenumber"))))) if street else ""
        items.append({
            "id": f"osm-{key}", "name": name, "address": address,
            "mapsUrl": f"https://www.openstreetmap.org/node/{key}",
            "primaryType": subtype, "category": {"kind": "place" if sights else "food", "type": subtype},
            "note": _SIGHTS[subtype] if sights else _label(tags.get("cuisine")), "attribution": "OpenStreetMap contributors",
        })
        if len(items) >= limit:
            break
    return items


async def _nearby_places(ctx, base: str, limit: int, *, sights: bool) -> str:
    label = "景点" if sights else "餐厅"
    if not base or _detect_intent(base) or base in {"我", "这里", "当前位置"}:
        raise ToolError("请先指定附近的地标或地址。", code="place_not_found")
    try:
        async with httpx.AsyncClient(timeout=20, trust_env=False, headers={"User-Agent": UA}) as client:
            response = await client.get(GEOCODER, params={"q": base, "limit": 1})
            response.raise_for_status()
            payload = response.json()
        features = payload.get("features") if isinstance(payload, dict) else None
        anchor = features[0] if isinstance(features, list) and features else None
        if not isinstance(anchor, dict):
            anchor = {}
        props, geo = anchor.get("properties"), anchor.get("geometry")
        coords = geo.get("coordinates") if isinstance(geo, dict) and geo.get("type") == "Point" else None
        name = _label(props.get("name")) if isinstance(props, dict) else ""
        if not name or not isinstance(coords, list) or len(coords) != 2 or not _valid_point(*coords):
            raise ToolError("未能确认搜索中心，请提供更具体的地标或地址。", code="place_not_found")
        items = await _overpass_near(coords[1], coords[0], limit, sights=sights)
    except (httpx.HTTPError, ValueError):
        raise ToolError(f"地点服务暂不可用，无法核实附近{label}。请勿猜测名称。", code="places_unavailable") from None
    if not items:
        raise ToolError(f"地图未返回可核实的{label}，不能据此判断附近没有{label}。", code="places_unavailable")
    center = " · ".join(dict.fromkeys(filter(None, (_label(props.get("city")), name))))
    center = center.translate(str.maketrans("[]<>", "［］＜＞"))
    status = f"景点 {len(items)} 处" if sights else f"餐厅 {len(items)} 家"
    availability = "开放状态" if sights else "营业状态"
    summary = f"{center} 周边 3 公里 · {status}\n© OpenStreetMap contributors · 非排名，{availability}未核实"
    data = native_cards.places(summary=summary, items=items)
    # The desktop text renderer indexes JavaScript UTF-16 units.
    data["cards"]["start"] = len(data["content"][:-2].encode("utf-16-le")) // 2
    facts = summary + "\n" + "\n".join(" · ".join(filter(None, (i["name"], i["address"], i["note"]))) for i in items)
    await ctx.add_message(CustomMessage("openmuse.richcard", data=data, for_model=facts))
    return facts


@tool(parallel=True, 
    description=(
        "Search real places/POIs (restaurants, attractions, stations, shops) via OpenStreetMap Photon "
        "For nearby restaurants or tourist sights, use a specific landmark followed by 附近餐厅 or 附近景点. Returns OpenStreetMap "
        "place listings, not rankings, opening status or reviews."
    ),
)
async def search_places(
    ctx,
    query: Annotated[str, Field(description="Place or POI query, e.g. 上海外滩 餐厅 or 迪士尼附近")],
    limit: Annotated[int, Field(ge=1, le=8)] = 6,
) -> str:
    intent = _detect_intent(query)
    base = _base_place(query)
    if intent == "food" and any(word in query for word in ("餐厅", "饭店", "吃饭", "美食", "好吃")):
        return await _nearby_places(ctx, base, limit, sights=False)
    if intent == "attraction":
        return await _nearby_places(ctx, base, limit, sights=True)
    async with httpx.AsyncClient(timeout=20, trust_env=False, headers={"User-Agent": UA}) as client:
        response = await client.get(GEOCODER, params={"q": base, "limit": 1})
        response.raise_for_status()
        payload = response.json()
    features = payload.get("features") or []
    # 未支持的意图不能把地理编码结果当作 POI 列表。
    # 明确让模型改用工作电脑浏览器打开高德/大众点评搜索，而不是编造店名。
    if intent:
        raise ToolError(
            f"地理编码不返回 POI 列表（{base}）。请改用 browser_open 打开 "
            f"https://www.amap.com/search?query={urllib.parse.quote(base + (' 餐厅' if intent == 'food' else ' 景点'))} "
            "，读取页面里的店名/评分/地址后再回答；不要凭记忆编造具体店铺。",
            code="use_browser_for_poi",
        )
    if not features:
        raise ToolError(f"没有找到相关地点：{query}", code="place_not_found")
    items: list[dict[str, Any]] = []
    lines: list[str] = []
    for idx, feat in enumerate(features[:limit], start=1):
        coords = feat.get("geometry", {}).get("coordinates") or []
        props = feat.get("properties") or {}
        name = str(props.get("name") or props.get("street") or query).strip()
        addr = " ".join(str(p) for p in (props.get("country"), props.get("state"), props.get("city"), props.get("district"), props.get("street"), props.get("housenumber")) if p)
        osm_value = str(props.get("osm_value") or "point_of_interest")
        osm_key = str(props.get("osm_key") or "place")
        kind = "food" if osm_value in {"restaurant", "cafe", "fast_food", "bar", "pub"} else "place"
        lon, lat = (float(coords[0]), float(coords[1])) if len(coords) == 2 else (0.0, 0.0)
        maps_url = (
            "https://uri.amap.com/marker?" + urllib.parse.urlencode({"position": f"{lon},{lat}", "name": name, "src": "orca", "coordinate": "wgs84", "callnative": "0"})
            if len(coords) == 2 else ""
        )
        items.append({
            "id": f"osm-{props.get('osm_id') or idx}",
            "name": name,
            "address": addr or name,
            "mapsUrl": maps_url,
            "primaryType": osm_value,
            "category": {"kind": kind, "type": osm_value},
            "note": f"{osm_key}/{osm_value}" + (f" · {addr}" if addr else ""),
            "attribution": "OpenStreetMap / 高德地图",
        })
        lines.append(f"- {name}（{addr or osm_value}）")
    summary = f"找到 {len(items)} 个与「{query}」相关的地点。"
    data = native_cards.places(summary=summary, items=items)
    await ctx.add_message(CustomMessage(cards.CARD_KIND, data=data))
    return summary + "\n" + "\n".join(lines)
