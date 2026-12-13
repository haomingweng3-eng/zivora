"""Live China Railway (12306) train search.

12306's ticket-list endpoint is public but fingerprinted; curl gets through
where urllib does not. The response is the same JSON the official web app
uses, including the current cash fares encoded in ``yp_info``. No account,
cookie or API key is required for searching.
"""
from __future__ import annotations

import datetime
import json
import logging
import re
import subprocess
import tempfile
import time
from typing import Any
from zoneinfo import ZoneInfo

QUERY = "https://kyfw.12306.cn/otn/leftTicket/queryG"
STATIONS = "https://kyfw.12306.cn/otn/resources/js/framework/station_name.js"
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
TZ = ZoneInfo("Asia/Shanghai")

# Seat column in the 12306 row and the price code inside yp_info.
SEATS = {
    "二等座": (30, "O"),
    "一等座": (31, "M"),
    "商务座": (32, "9"),
}

_station_cache: tuple[float, dict[str, Any]] | None = None


def _curl(url: str, *, timeout: int = 30, cookie: str | None = None) -> str:
    command = ["curl", "-sS", "-L", "-m", str(timeout), "--noproxy", "*", "-A", UA,
               "-H", "Referer: https://kyfw.12306.cn/otn/leftTicket/init"]
    if cookie:
        command += ["-b", cookie, "-c", cookie]
    command.append(url)
    result = subprocess.run(command, capture_output=True, timeout=timeout + 10)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.decode("utf-8", "ignore")[:200] or "12306 连接失败")
    return result.stdout.decode("utf-8", "ignore")


def _cookies() -> str:
    """12306 hands out an anti-bot cookie on the ticket page; queryG needs it."""
    handle = tempfile.NamedTemporaryFile(prefix="orca-12306-", suffix=".cookies", delete=False)
    handle.close()
    init = ("https://kyfw.12306.cn/otn/leftTicket/init?linktypeid=dc"
            "&fs=%E4%B8%8A%E6%B5%B7%E8%99%B9%E6%A1%A5,AOH"
            "&ts=%E5%8C%97%E4%BA%AC%E5%8D%97,VNP&date=2026-12-20&flag=N,N,Y")
    try:
        _curl(init, cookie=handle.name)
    except Exception:
        logging.getLogger(__name__).warning("12306 cookie bootstrap failed", exc_info=True)
    return handle.name


def stations() -> dict[str, Any]:
    """Return {'by_name': {站名: code}, 'by_city': {城市: [(站名, code)]}}."""
    global _station_cache
    if _station_cache and _station_cache[0] > datetime.datetime.now().timestamp() - 86400:
        return _station_cache[1]
    cookie = _cookies()
    text = _curl(STATIONS, cookie=cookie)
    by_name: dict[str, str] = {}
    by_city: dict[str, list[tuple[str, str]]] = {}
    for row in re.findall(r"@[^@]+", text):
        parts = row.lstrip("@").split("|")
        if len(parts) < 8 or not parts[1] or not parts[2]:
            continue
        name, code, city = parts[1], parts[2], parts[7] or parts[1]
        by_name[name] = code
        by_city.setdefault(city, []).append((name, code))
    data = {"by_name": by_name, "by_city": by_city}
    _station_cache = (datetime.datetime.now().timestamp(), data)
    return data


def resolve(name: str) -> tuple[str, str]:
    """Resolve a station or city name to (display name, telecode)."""
    clean = name.strip().removesuffix("站").removesuffix("市")
    if re.fullmatch(r"[A-Z]{3}", clean.upper()):
        return clean.upper(), clean.upper()
    table = stations()
    if clean in table["by_name"]:
        return clean, table["by_name"][clean]
    options = table["by_city"].get(clean) or []
    if not options:
        raise ValueError(f"没有找到车站：{name}；请写具体站名，例如 上海虹桥")
    exact = [item for item in options if item[0] == clean]
    if exact:
        return exact[0]
    if len(options) > 1:
        names = "、".join(item[0] for item in options[:8])
        raise ValueError(f"{name} 有多个车站（{names}），请指定具体站名")
    return options[0]


def _price(yp_info: str, code: str) -> int | None:
    if not yp_info:
        return None
    if code == "9":
        # Business class is the first segment of yp_info, e.g. 9187000005...
        match = re.match(r"9(\d{4})", yp_info)
    else:
        match = re.search(rf"{code}(\d{{4}})", yp_info)
    return int(match.group(1)) if match else None


def _available(raw: str) -> bool:
    return bool(raw) and raw not in ("无", "*", "0")


def _duration(text: str) -> str:
    match = re.fullmatch(r"(\d{2}):(\d{2})", text or "")
    if not match:
        return text or ""
    hours, minutes = int(match.group(1)), int(match.group(2))
    return f"{hours}小时{minutes:02d}分"


def parse(payload: dict[str, Any], *, origin: str, destination: str, date: str,
          seat: str = "二等座", adults: int = 1, limit: int = 40,
          dep_code: str | None = None, arr_code: str | None = None,
          dep_codes: set[str] | None = None, arr_codes: set[str] | None = None) -> dict[str, Any]:
    """Parse a 12306 ticket-list response into rows and a Markdown table."""
    if seat not in SEATS:
        raise ValueError("目前支持二等座、一等座、商务座")
    column, code = SEATS[seat]
    rows: list[dict[str, Any]] = []
    for raw in (payload.get("data") or {}).get("result") or []:
        fields = raw.split("|")
        if len(fields) <= 39:
            continue
        if dep_code and fields[6] != dep_code:
            continue
        if arr_code and fields[7] != arr_code:
            continue
        if dep_codes and fields[6] not in dep_codes:
            continue
        if arr_codes and fields[7] not in arr_codes:
            continue
        price = _price(fields[39], code)
        if price is None:
            continue
        rows.append({
            "code": fields[3],
            "from": fields[6],
            "to": fields[7],
            "depart": fields[8],
            "arrive": fields[9],
            "duration": _duration(fields[10]),
            "available": _available(fields[column]),
            "price": price,
            "train_no": fields[2],
            "date": date,
        })
    rows.sort(key=lambda item: (item["depart"], item["code"]))
    total = len(rows)
    all_rows = rows
    rows = rows[: max(1, limit)]
    weekday = "一二三四五六日"[datetime.date.fromisoformat(date).weekday()]
    sold = [row["code"] for row in rows if not row["available"]]
    noun = "高铁" if all(row["code"][:1] in "GDC" for row in rows) else "列车"
    lines = [
        f"{date.replace('-', ' 年 ', 1).replace('-', ' 月 ', 1)} 日（周{weekday}）{origin}到{destination}"
        f"共有 {total} 趟{noun}，数据来自 12306 当天的查询。下面是{seat}票价，{adults} 位成人。",
    ]
    if sold:
        lines.append(f"除了 {'、'.join(sold[:8])} {seat}已经售完，其余车次查询时{seat}都有票。")
    lines += [
        "",
        f"| 车次 | {origin}发车 | {destination}到达 | 历时 | {seat} |",
        "|---|---|---|---|---|",
    ]
    for row in rows:
        price = f"¥{row['price']}" + ("" if row["available"] else "（售完）")
        lines.append(f"| {row['code']} | {row['depart']} | {row['arrive']} | {row['duration']} | {price} |")
    if all_rows:
        low = min(row["price"] for row in all_rows)
        fast = min(row["duration"] for row in all_rows if "小时" in row["duration"])
        cheap_codes = [row["code"] for row in all_rows if row["price"] == low]
        fast_codes = [row["code"] for row in all_rows if row["duration"] == fast]
        lines += ["", f"{seat}最便宜的是 {' 和 '.join(cheap_codes[:4])}，"
                       f"{'都是' if len(cheap_codes) > 1 else '是'} ¥{low}。"
                       f"最快的是 {' 和 '.join(fast_codes[:4])}，"
                       f"{'都是' if len(fast_codes) > 1 else '是'} {fast}。"
                       "余票会随时变化，以 12306 购票时显示的为准。"]
    return {"summary": lines[0], "text": "\n".join(lines), "rows": rows, "count": total, "shown": len(rows),
            "seat": seat, "origin": origin, "destination": destination, "date": date}


def search(origin: str, destination: str, date: str, seat: str = "二等座",
           adults: int = 1, limit: int = 40) -> dict[str, Any]:
    datetime.date.fromisoformat(date)
    dep_name, dep_code = resolve(origin)
    arr_name, arr_code = resolve(destination)
    cookie = _cookies()

    def fetch(dep: str, arr: str) -> dict[str, Any]:
        query = (f"{QUERY}?leftTicketDTO.train_date={date}&leftTicketDTO.from_station={dep}"
                 f"&leftTicketDTO.to_station={arr}&purpose_codes=ADULT")
        last = ""
        for attempt in range(3):
            text = _curl(query, cookie=cookie)
            last = text.strip()
            if last.startswith("{"):
                try:
                    payload = json.loads(last)
                    if payload.get("httpstatus") in (None, 200) and payload.get("status") is not False:
                        return payload
                except ValueError:
                    pass
            time.sleep(0.8 + attempt * 0.7)
        raise RuntimeError("12306 没有返回有效数据" + (f"：{last[:120]}" if last else ""))

    payload = fetch(dep_code, arr_code)
    tokens = list((payload.get("data") or {}).get("result") or [])
    if tokens:
        direct = parse(payload, origin=dep_name, destination=arr_name, date=date,
                       seat=seat, adults=adults, limit=limit, dep_code=dep_code, arr_code=arr_code)
        # 12306 会返回一批"同城其它站"的车次；按精确站过滤后可能一条不剩
        # （例如青岛→上海：直达车都在青岛北/上海虹桥），这时必须按同城车站再查。
        if direct.get("count"):
            return direct

    # 单个站对没结果时，按同城其它车站再查（12306 网页版也是这么做的）：
    # 例如「青岛→上海」在青岛站没有直达，实际车次在青岛北/上海虹桥。
    table = stations()

    def ranked(city: str, exclude: str) -> list[tuple[str, str]]:
        options = [item for item in (table["by_city"].get(city) or []) if item[1] != exclude]
        prefix = sorted([item for item in options if item[0].startswith(city)], key=lambda item: len(item[0]))
        rest = [item for item in options if not item[0].startswith(city)]
        return prefix + rest

    dep_options = ranked(dep_name, dep_code)[:4]
    arr_options = ranked(arr_name, arr_code)[:4]
    pairs = [(dep_code, arr_code)] + [(d[1], arr_code) for d in dep_options] + \
            [(dep_code, a[1]) for a in arr_options] + \
            [(d[1], a[1]) for d in dep_options for a in arr_options]
    seen_pairs = set()
    merged: list[str] = []
    used_dep, used_arr = {dep_code}, {arr_code}
    for dep, arr in pairs:
        if (dep, arr) in seen_pairs:
            continue
        seen_pairs.add((dep, arr))
        try:
            more = fetch(dep, arr)
        except Exception:
            time.sleep(0.8)
            continue
        got = list((more.get("data") or {}).get("result") or [])
        if got:
            merged.extend(got)
            used_dep.add(dep)
            used_arr.add(arr)
        if len(merged) >= max(limit, 10):
            break
        time.sleep(0.8)
    if not merged:
        return parse(payload, origin=dep_name, destination=arr_name, date=date,
                     seat=seat, adults=adults, limit=limit, dep_code=dep_code, arr_code=arr_code)
    # 12306 返回的是"城市级"结果（查青岛站也会带出青岛北/上海虹桥的车次），
    # 所以合并后按同城车站集合过滤，而不是只认单站。
    city_dep = {code for _, code in (table["by_city"].get(dep_name) or [(dep_name, dep_code)])}
    city_arr = {code for _, code in (table["by_city"].get(arr_name) or [(arr_name, arr_code)])}
    deduped: dict[str, str] = {}
    for raw in merged:
        fields = raw.split("|")
        if len(fields) > 3:
            deduped.setdefault(fields[2] + "|" + fields[3], raw)
    return parse({"data": {"result": list(deduped.values())}}, origin=dep_name, destination=arr_name,
                 date=date, seat=seat, adults=adults, limit=limit,
                 dep_codes=city_dep, arr_codes=city_arr)
