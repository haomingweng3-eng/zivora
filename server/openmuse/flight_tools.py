"""Live one-way flight fares from Trip.com's flight-list service.

The results page itself is bot-challenged, but the JSON service behind it is
not; one POST returns the whole result set for a route and date.
"""
from __future__ import annotations

import datetime
import json
import re
import subprocess
from typing import Any

from openmuse import native_cards
from openmuse.hotel_tools import _proxy  # same proxy discovery

ENDPOINT = "https://www.trip.com/restapi/soa2/27015/FlightListSearchSSE"
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")

CITY_CODES = {
    "北京": "BJS", "上海": "SHA", "广州": "CAN", "深圳": "SZX", "成都": "CTU",
    "重庆": "CKG", "杭州": "HGH", "南京": "NKG", "青岛": "TAO", "西安": "SIA",
    "武汉": "WUH", "长沙": "CSX", "厦门": "XMN", "昆明": "KMG", "三亚": "SYX",
    "天津": "TSN", "大连": "DLC", "哈尔滨": "HRB", "沈阳": "SHE", "郑州": "CGO",
    "济南": "TNA", "合肥": "HFE", "福州": "FOC", "宁波": "NGB", "无锡": "WUX",
    "珠海": "ZUH", "桂林": "KWL", "贵阳": "KWE", "南宁": "NNG", "海口": "HAK",
    "乌鲁木齐": "URC", "兰州": "LHW", "太原": "TYN", "石家庄": "SJW", "长春": "CGQ",
    "南昌": "KHN", "温州": "WNZ", "常州": "CZX", "徐州": "XUZ", "泉州": "JJN",
}


def _code(city: str) -> str:
    name = city.strip().upper()
    if re.fullmatch(r"[A-Z]{3}", name):
        return name
    return CITY_CODES.get(city.strip().removesuffix("市"), "")


def _post(payload: dict[str, Any], proxy: str | None) -> str:
    # Trip fingerprints the TLS handshake, so use curl rather than urllib.
    command = ["curl", "-sS", "-m", "45", "-X", "POST", ENDPOINT,
               "-H", "Content-Type: application/json",
               "-H", "Accept: text/event-stream",
               "-H", "Origin: https://www.trip.com",
               "-H", "Referer: https://www.trip.com/flights/",
               "-A", UA, "--data-binary", "@-"]
    if proxy:
        command[1:1] = ["-x", proxy]
    result = subprocess.run(command, input=json.dumps(payload).encode(),
                            capture_output=True, timeout=60)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.decode("utf-8", "ignore")[:200] or "航班服务连接失败")
    return result.stdout.decode("utf-8", "ignore")


def _body(dep: str, arr: str, date: str, adults: int) -> dict[str, Any]:
    return {
        "mode": 0,
        "searchCriteria": {
            "grade": 1, "realGrade": 1, "tripType": 1, "journeyNo": 1,
            "passengerInfoType": {"adultCount": max(1, adults), "childCount": 0, "infantCount": 0},
            "journeyInfoTypes": [{"journeyNo": 1, "departDate": date, "departCode": dep,
                                  "arriveCode": arr, "departAirport": "", "arriveAirport": ""}],
            "policyId": None,
        },
        "sortInfoType": {"direction": True, "orderBy": "Direct", "topList": []},
        "tagList": [], "flagList": ["NEED_RESET_SORT"],
        "filterType": {"filterFlagTypes": [], "queryItemSettings": [], "studentsSelectedStatus": True},
        "abtList": [],
        "head": {
            "cid": "", "ctok": "", "cver": "3", "lang": "01", "sid": "8888", "syscode": "40",
            "auth": "", "xsid": "",
            "extension": [{"name": "source", "value": "ONLINE"},
                          {"name": "sotpGroup", "value": "Trip"},
                          {"name": "sotpLocale", "value": "zh-CN"},
                          {"name": "sotpCurrency", "value": "CNY"},
                          {"name": "useDistributionType", "value": "1"}],
            "Locale": "zh-CN", "Language": "zh", "Currency": "CNY",
            "ClientID": "", "appid": "700020",
        },
    }


def _local(iso: str) -> str:
    stamp = datetime.datetime.fromisoformat(iso)
    return stamp.strftime("%Y-%m-%dT%H:%M")


def search(origin: str, destination: str, date: str, adults: int = 1, limit: int = 5) -> dict[str, Any]:
    dep, arr = _code(origin), _code(destination)
    if not dep or not arr:
        raise ValueError("暂时只支持常见城市名或三字机场代码，例如 青岛/TAO、上海/SHA")
    datetime.date.fromisoformat(date)
    text = _post(_body(dep, arr, date, adults), _proxy())
    frames = [line[5:] for line in text.splitlines() if line.startswith("data:") and len(line) > 6]
    if not frames:
        raise RuntimeError("航班服务没有返回结果")
    data = json.loads(frames[0])
    airlines = {item["code"]: item["name"] for item in data.get("airlineList") or []}
    airports = {item["code"]: item.get("airportWithCityName") or item["name"]
                for item in data.get("airportList") or []}
    cities = {item["code"]: item["name"] for item in data.get("cityList") or []}
    offers = []
    for itinerary in data.get("itineraryList") or []:
        journeys = itinerary.get("journeyList") or []
        if not journeys:
            continue
        segments = journeys[0].get("transSectionList") or []
        if len(segments) != 1:
            continue
        segment = segments[0]
        policies = itinerary.get("policies") or []
        priced = [p for p in policies if (p.get("price") or {}).get("totalPrice")]
        if not priced:
            continue
        policy = min(priced, key=lambda p: p["price"]["totalPrice"])
        price = int(policy["price"]["totalPrice"])
        flight = segment.get("flightInfo") or {}
        dep_point, arr_point = segment["departPoint"], segment["arrivePoint"]
        offers.append({
            "airline": airlines.get(flight.get("airlineCode"), flight.get("airlineCode") or ""),
            "price": price,
            "label": "直飞",
            "legs": [{
                "from_code": dep_point.get("airportCode") or dep_point.get("cityCode") or dep,
                "from_airport": airports.get(dep_point.get("airportCode"), dep_point.get("airportCode") or dep),
                "from_city": cities.get(dep_point.get("cityCode"), origin),
                "to_code": arr_point.get("airportCode") or arr_point.get("cityCode") or arr,
                "to_airport": airports.get(arr_point.get("airportCode"), arr_point.get("airportCode") or arr),
                "to_city": cities.get(arr_point.get("cityCode"), destination),
                "airline": airlines.get(flight.get("airlineCode"), flight.get("airlineCode") or ""),
                "airline_code": flight.get("airlineCode") or "",
                "flight_number": flight.get("flightNo") or "",
                "depart": _local(segment["departDateTime"]),
                "arrive": _local(segment["arriveDateTime"]),
                "duration_min": int(segment.get("duration") or 0),
                "aircraft": (flight.get("craftInfo") or {}).get("name") or "",
            }],
        })
    if not offers:
        raise RuntimeError("这个日期没有查到直飞航班")
    offers.sort(key=lambda offer: offer["price"])
    offers = offers[: max(1, limit)]
    cheapest = offers[0]
    leg = cheapest["legs"][0]
    per_adult = round(cheapest["price"] / max(1, adults))
    summary = (f"{leg['from_city']} → {leg['to_city']} {date} 直飞，最低 ¥{per_adult}/人"
               f"（{leg['airline']} {leg['flight_number']}，{leg['depart'][11:16]}–{leg['arrive'][11:16]}）。")
    card = native_cards.flights(
        summary=summary, offers=offers, passengers=adults, source="trip",
        source_url=f"https://www.trip.com/flights/showfarefirst?dcity={dep.lower()}&acity={arr.lower()}"
                   f"&ddate={date}&triptype=ow&class=y&quantity={max(1, adults)}&curr=CNY&locale=zh-CN",
    )
    return {"summary": summary, "card": card, "offers": offers}


def combine_fares(outbound, inbound, adults):
    """Pair independent live quotes. Do not promise a joint booking."""
    pairs = []
    for out in outbound["offers"]:
        for back in inbound["offers"]:
            a, b = out["legs"][0], back["legs"][0]
            if a["arrive"] >= b["depart"]:
                continue
            pairs.append({"legs": [a, b], "price": out["price"] + back["price"],
                          "label": "两张单程票合计"})
    if not pairs:
        raise ValueError("没有找到时间可衔接的往返组合")
    pairs.sort(key=lambda item: item["price"])
    best = pairs[0]
    a, b = best["legs"]
    summary = (f"{a['from_city']} ⇄ {a['to_city']}，{adults} 人往返直飞，"
               f"两张单程票分开购买，所查最低合计 ¥{best['price']}。"
               f"去程 {a['flight_number']} {a['depart']}，返程 {b['flight_number']} {b['depart']}。")
    card = native_cards.flights(summary="往返分开购票，价格为全部乘客合计。", offers=pairs, passengers=adults,
                                source="trip", source_url="https://www.trip.com/flights/")
    return {"summary": summary, "card": card, "offers": pairs}
