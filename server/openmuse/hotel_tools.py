"""Live hotel search from Trip.com's server-rendered list page.

No API key: the page ships its result set as Next.js RSC data, including room
prices for the requested dates.  Trip.com is a foreign site here, so the
request goes through the local proxy when one is available.
"""
from __future__ import annotations

import datetime
import json
import os
import re
import socket
import subprocess
import time
import urllib.parse
import urllib.request
from typing import Any

from openmuse import native_cards

try:
    from opencc import OpenCC

    _t2s = OpenCC("t2s").convert
except Exception:  # pragma: no cover - optional dependency
    _t2s = lambda text: text

UA =("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
SUGGEST = "https://m.ctrip.com/restapi/soa2/21881/json/gaHotelSearchEngine"
LIST = "https://hk.trip.com/hotels/list"
ZONE_LIST = "https://hk.trip.com/hotels/list/searchresults"

_proxy_cache: tuple[float, str | None] = (0.0, None)


def _reachable(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.4):
            return True
    except OSError:
        return False


def _system_proxy() -> str | None:
    try:
        out = subprocess.run(["scutil", "--proxy"], capture_output=True, text=True, timeout=3).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    match = re.search(r"HTTPSPort\s*:\s*(\d+)", out)
    if match and _reachable(int(match.group(1))):
        return f"http://127.0.0.1:{match.group(1)}"
    return None


def _proxy() -> str | None:
    global _proxy_cache
    stamp, value = _proxy_cache
    if time.time() - stamp < 60:
        return value
    candidates = []
    for key in ("HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy"):
        raw = os.environ.get(key)
        if not raw:
            continue
        match = re.search(r"127\.0\.0\.1:(\d+)", raw)
        if match and _reachable(int(match.group(1))):
            candidates.append(f"http://127.0.0.1:{match.group(1)}")
    value = candidates[0] if candidates else _system_proxy()
    _proxy_cache = (time.time(), value)
    return value


def _get(url: str, *, proxied: bool = False, timeout: float = 30.0) -> str:
    handlers: list[Any] = []
    proxy = _proxy() if proxied else None
    handlers.append(urllib.request.ProxyHandler({"http": proxy, "https": proxy} if proxy else {}))
    opener = urllib.request.build_opener(*handlers)
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept-Language": "zh-CN,zh;q=0.9",
        "Accept": "text/html,application/json;q=0.9,*/*;q=0.8",
    })
    with opener.open(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", "ignore")


def _suggest(keyword: str, city_id: int | None = None) -> list[dict[str, Any]]:
    query = {"keyword": keyword}
    if city_id:
        query["cityId"] = str(city_id)
    url = SUGGEST + "?" + urllib.parse.urlencode(query)
    raw = _get(url)
    data = json.loads(raw)
    return data.get("Response", {}).get("searchResults") or []


def _city(city: str) -> tuple[int, str]:
    name = city.strip().removesuffix("市")
    try:
        results = _suggest(name)
    except Exception:
        results = []
    for item in results:
        if item.get("type") == "City" and str(item.get("word", "")).removesuffix("市") == name:
            return int(item["cityId"]), str(item.get("cityName") or name)
    for item in results:
        if item.get("type") == "City":
            return int(item["cityId"]), str(item.get("cityName") or name)
    raise RuntimeError(f"未找到城市：{city}")


def _zone(area: str, city_id: int) -> tuple[int, str] | None:
    try:
        results = _suggest(area, city_id)
    except Exception:
        return None
    for wanted in ("Zone", "District", "Landmark"):
        for item in results:
            if item.get("type") == wanted and item.get("id"):
                return int(item["id"]), str(item.get("word") or area)
    return None


def _rsc_blob(html: str) -> str:
    chunks = re.findall(r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)', html, re.S)
    return "".join(json.loads(chunk) for chunk in chunks)


def _init_list(blob: str) -> dict[str, Any]:
    index = blob.find('"initListData":')
    if index < 0:
        raise RuntimeError("页面里没有酒店列表数据")
    start = blob.find("{", index)
    depth = 0
    in_string = False
    escaped = False
    for pos in range(start, len(blob)):
        char = blob[pos]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return json.loads(blob[start:pos + 1])
    raise RuntimeError("酒店列表数据不完整")


def _int(text: Any) -> int:
    return int(re.sub(r"[^\d]", "", str(text or "0")) or 0)


def _parse_page(html: str) -> list[dict[str, Any]]:
    data = _init_list(_rsc_blob(html))
    hotels = []
    for item in data.get("hotelList") or []:
        info = item.get("hotelInfo") or {}
        name = (info.get("nameInfo") or {}).get("name")
        if not name:
            continue
        rooms = item.get("roomInfo") or []
        priced = [room for room in rooms if (room.get("priceInfo") or {}).get("price")]
        if not priced:
            continue
        price_info = priced[0]["priceInfo"]
        total = _int(re.search(r"CNY\s*([\d,]+)", price_info.get("priceExplanation") or "").group(1)) \
            if re.search(r"CNY\s*([\d,]+)", price_info.get("priceExplanation") or "") else None
        position = info.get("positionInfo") or {}
        coords = {c.get("gcoordType"): c for c in position.get("mapCoordinate") or []}
        coord = coords.get("WGS84") or coords.get("GCJ02") or coords.get("BD09") or {}
        if not coord.get("latitude"):
            continue
        comment = info.get("commentInfo") or {}
        score = float(comment.get("commentScore") or 0)
        images = ((info.get("hotelImages") or {}).get("multiImgs") or [])
        hotels.append({
            "name": _t2s(name),
            "latitude": float(coord["latitude"]),
            "longitude": float(coord["longitude"]),
            "address": _t2s(position.get("address") or ""),
            "city": _t2s(position.get("cityName") or ""),
            "area": _t2s(" / ".join(position.get("zoneNames") or [])),
            "description": _t2s(position.get("positionDesc") or ""),
            "stars": int((info.get("hotelStar") or {}).get("star") or 0),
            "score": round(score, 1) if score else 0,
            "reviews": _int(comment.get("commenterNumber")),
            "price_cny": int(price_info["price"]),
            "total_cny": total,
            "photos": [img.get("url") for img in images if img.get("url")][:4],
        })
    return hotels


def search(city: str, check_in: str, check_out: str, area: str = "",
           adults: int = 1, rooms: int = 1, limit: int = 6) -> dict[str, Any]:
    """Search live hotel prices and build a native hotels card payload."""
    start = datetime.date.fromisoformat(check_in)
    end = datetime.date.fromisoformat(check_out)
    if end <= start:
        raise ValueError("退房日期必须晚于入住日期")
    city_id, city_name = _city(city)
    zone = _zone(area, city_id) if area else None
    params = {
        "city": city_id,
        "checkin": check_in,
        "checkout": check_out,
        "curr": "CNY",
        "adult": max(1, adults),
    }
    if zone:
        params.update({"zone": zone[0], "searchWord": zone[1]})
        url = ZONE_LIST + "?" + urllib.parse.urlencode(params)
    else:
        url = LIST + "?" + urllib.parse.urlencode(params)
    hotels = _parse_page(_get(url, proxied=True))
    if area:
        needle = area.removesuffix("区").removesuffix("度假区")
        matched = [h for h in hotels if needle in (h["name"] + h["description"] + h["area"])]
        if matched:
            hotels = matched + [h for h in hotels if h not in matched]
    hotels = hotels[: max(1, limit)]
    if not hotels:
        raise RuntimeError("这家酒店当前日期没有可订房型")
    place = _t2s(zone[1]) if zone else city_name
    anchor = hotels[0]
    summary_bits = [f"{h['name']} 约 ¥{h['price_cny']}/晚" for h in hotels[:3]]
    summary = f"{place} {check_in} 至 {check_out}：" + "；".join(summary_bits) + "。"
    card = native_cards.hotels(
        summary=summary,
        place=place,
        latitude=anchor["latitude"],
        longitude=anchor["longitude"],
        check_in=check_in,
        check_out=check_out,
        entries=hotels,
        adults=adults,
        rooms=rooms,
    )
    return {"summary": summary, "card": card, "hotels": hotels, "place": place}
