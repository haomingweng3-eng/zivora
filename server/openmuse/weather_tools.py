"""Keyless weather data for the native weather card (Open-Meteo).

Geocoding and forecast are public APIs; no account or key. WMO codes are
mapped onto the WeatherKit condition names the renderer already understands.
"""
from __future__ import annotations

import datetime
from typing import Annotated, Any
from zoneinfo import ZoneInfo

import httpx
from pydantic import Field
from work_agent_sdk import CustomMessage, ToolError, tool

from openmuse import native_cards

GEOCODE = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST = "https://api.open-meteo.com/v1/forecast"

WMO = {
    0: ("Clear", "晴"),
    1: ("MostlyClear", "大致晴朗"),
    2: ("PartlyCloudy", "多云"),
    3: ("Cloudy", "阴"),
    45: ("Fog", "雾"),
    48: ("Fog", "雾凇"),
    51: ("Drizzle", "小毛毛雨"),
    53: ("Drizzle", "毛毛雨"),
    55: ("Drizzle", "强毛毛雨"),
    56: ("FreezingDrizzle", "冻毛毛雨"),
    57: ("FreezingDrizzle", "强冻毛毛雨"),
    61: ("Rain", "小雨"),
    63: ("Rain", "中雨"),
    65: ("HeavyRain", "大雨"),
    66: ("FreezingRain", "冻雨"),
    67: ("FreezingRain", "强冻雨"),
    71: ("Snow", "小雪"),
    73: ("Snow", "中雪"),
    75: ("Snow", "大雪"),
    77: ("Snow", "米雪"),
    80: ("Rain", "阵雨"),
    81: ("Rain", "强阵雨"),
    82: ("HeavyRain", "暴雨"),
    85: ("Snow", "阵雪"),
    86: ("Snow", "强阵雪"),
    95: ("Thunderstorm", "雷阵雨"),
    96: ("Thunderstorm", "雷阵雨伴冰雹"),
    99: ("Thunderstorm", "强雷阵雨伴冰雹"),
}


def condition(code: int) -> tuple[str, str]:
    return WMO.get(code, ("Cloudy", "阴"))


def _ms(iso: str, tz: str) -> int:
    return int(datetime.datetime.fromisoformat(iso).replace(tzinfo=ZoneInfo(tz)).timestamp() * 1000)


async def fetch(city: str) -> tuple[dict[str, Any], dict[str, Any]]:
    async with httpx.AsyncClient(timeout=20, trust_env=False) as client:
        geo = await client.get(GEOCODE, params={"name": city, "count": 1, "language": "zh", "format": "json"})
        geo.raise_for_status()
        results = (geo.json() or {}).get("results") or []
        if not results:
            raise ToolError(f"没有找到城市：{city}", code="not_found")
        place = results[0]
        response = await client.get(FORECAST, params={
            "latitude": place["latitude"],
            "longitude": place["longitude"],
            "current": "temperature_2m,apparent_temperature,relative_humidity_2m,is_day,weather_code,wind_speed_10m",
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,precipitation_sum,snowfall_sum,sunrise,sunset",
            "hourly": "temperature_2m,weather_code,precipitation_probability,is_day,snowfall",
            "timezone": "auto",
            "forecast_days": 10,
        })
        response.raise_for_status()
        return place, response.json()


def _at(series, field, index):
    # Open-Meteo columns can be shorter than time; never compact individual columns.
    values = series.get(field) or []
    return values[index] if index < len(values) else None


def _day(daily, index, tz):
    def get(field):
        return _at(daily, field, index)

    code = get("weather_code")
    low, high = get("temperature_2m_min"), get("temperature_2m_max")
    chance, mm, snow = get("precipitation_probability_max"), get("precipitation_sum"), get("snowfall_sum")
    if not get("time") or code not in WMO or None in (low, high, chance, mm, snow):
        return None
    return {
        "date": get("time"), "condition": condition(code)[0],
        "max_c": high, "min_c": low, "precip_chance": chance / 100,
        "precip_type": "rain" if chance >= 30 else "clear",
        "precip_mm": mm, "snow_mm": snow * 10,
        "sunrise_ms": _ms(get("sunrise"), tz) if get("sunrise") else None,
        "sunset_ms": _ms(get("sunset"), tz) if get("sunset") else None,
    }


def _hour(hourly, index, tz):
    def get(field):
        return _at(hourly, field, index)

    code, temp = get("weather_code"), get("temperature_2m")
    chance, daylight, snow = get("precipitation_probability"), get("is_day"), get("snowfall")
    if not get("time") or code not in WMO or None in (temp, chance, daylight, snow):
        return None
    return {
        "start_ms": _ms(get("time"), tz), "condition": condition(code)[0],
        "temperature_c": temp, "daylight": bool(daylight), "precip_chance": chance / 100,
        "precip_type": "rain" if chance >= 30 else "clear", "snow_mm": snow * 10,
    }


def _forecast_details(daily, index):
    low = _at(daily, "temperature_2m_min", index)
    high = _at(daily, "temperature_2m_max", index)
    details = []
    if low is not None and high is not None:
        details.append(f"{low:g}–{high:g}°C")
    elif low is not None:
        details.append(f"最低 {low:g}°C，最高温暂无数据")
    elif high is not None:
        details.append(f"最高 {high:g}°C，最低温暂无数据")
    outlook = WMO.get(_at(daily, "weather_code", index))
    if outlook:
        details.append(f"预计{outlook[1]}")
    mm = _at(daily, "precipitation_sum", index)
    if mm is not None:
        details.append(f"预计降水 {mm:g} 毫米")
    chance = _at(daily, "precipitation_probability_max", index)
    if chance is not None:
        details.append(f"最高降水概率 {chance:g}%")
    return details


@tool(parallel=True,
    description=(
        "Look up live weather for a city and show the native weather card. "
        "Use it whenever the user asks about current weather or the forecast; "
        "it fetches real data, so never invent temperatures."
    ),
)
async def weather_report(
    ctx,
    city: Annotated[str, Field(description="City name, e.g. 上海 or Shanghai")],
    day_offset: Annotated[int, Field(ge=0, le=6, description="Local forecast day: today 0, 明天 tomorrow 1, 后天 2")] = 0,
) -> str:
    place, data = await fetch(city)
    tz = data.get("timezone") or "Asia/Shanghai"
    current = data.get("current") or {}
    daily = data.get("daily") or {}
    hourly = data.get("hourly") or {}
    location = place.get("name") or city
    date = _at(daily, "time", day_offset)
    if not date:
        raise ToolError("目标日期暂无预报", code="bad_weather")
    # Resolve the requested day on the original time axis before rejecting partial rows.
    days = [_day(daily, i, tz) for i in range(min(7, len(daily["time"])))]
    hours = [row for i in range(len(hourly.get("time") or [])) if (row := _hour(hourly, i, tz))]
    details = _forecast_details(daily, day_offset)
    periods = []
    for start, end in [(0, 6), (6, 12), (12, 18), (18, 24)]:
        values = [prob for stamp, prob in zip(hourly.get("time") or [], hourly.get("precipitation_probability") or [])
                  if stamp and stamp.startswith(date) and start <= int(stamp[11:13]) < end and prob is not None]
        if values:
            periods.append(f"{start}–{end}时最高降水概率{max(values)}%")
    bounds_missing = all(_at(daily, key, day_offset) is None for key in ("temperature_2m_min", "temperature_2m_max"))
    if bounds_missing:
        # Preserve actual sample times, never treat a partial hourly range as the day's high/low.
        samples = [(stamp[11:16], value) for stamp, value in
                   zip(hourly.get("time") or [], hourly.get("temperature_2m") or [])
                   if stamp and stamp.startswith(date) and value is not None]
        if samples:
            points = [samples[i] for i in sorted({0, len(samples) // 2, len(samples) - 1})]
            details.append("当地逐时温度：" + "、".join(f"{t} {v:g}°C" for t, v in points))
    if not details and not periods:
        details.append("当日预报暂无数据")
    elif bounds_missing:
        details.append("当日高低温暂无数据")
    forecast = f"{location} {date}，" + "，".join(details) + "。"
    facts = forecast + ("当地时间：" + "，".join(periods) + "。" if periods else "")
    now_code = current.get("weather_code")
    reading = current.get("temperature_2m")
    current_ok = now_code in WMO and reading is not None and current.get("is_day") is not None
    now = f"{location}现在 {round(reading)}°C，{condition(now_code)[1]}。" if current_ok else ""
    if not day_offset:
        facts = now + facts

    # The native card requires complete current readings and a dated daily row.
    if not current_ok or days[day_offset] is None:
        notice = "" if current_ok else "当前实况不完整。"
        content = f"{facts}{notice}来源：Open-Meteo"
        await ctx.add_message(CustomMessage("openmuse.weather_summary", data={"content": content}, for_model=content))
        return content + "。已展示文字预报，不要推测缺失数据。"

    code_name = condition(now_code)[0]
    temp = float(reading)
    summary = forecast if day_offset else now
    if len(hours) < len(hourly.get("time") or []):
        notice = "逐小时预报部分缺失。" if hours else "逐小时明细不完整。"
        summary += notice + ("当地时间：" + "，".join(periods) + "。" if periods else "")
        facts += notice
    try:
        payload = native_cards.weather(
            summary=summary,
            location=location,
            query=city,
            timezone=tz,
            date_day=date,
            condition=code_name,
            temperature_c=temp,
            apparent_c=current.get("apparent_temperature"),
            humidity=(float(current.get("relative_humidity_2m")) / 100) if current.get("relative_humidity_2m") is not None else None,
            uv_index=None,
            wind_kph=current.get("wind_speed_10m"),
            days=[day for day in days if day is not None],
            hours=hours,
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ToolError(f"天气数据不完整：{exc}", code="bad_weather") from None
    weather = payload["cards"]["items"][0]["card"]["weather"]
    weather["attributionUrl"] = "https://open-meteo.com/"
    weather["current"]["daylight"] = bool(current["is_day"])
    await ctx.add_message(CustomMessage("openmuse.richcard", data=payload, for_model=facts))
    return facts + "已展示天气卡。根据所问日期和时段直接给出建议，勿混用当前天气。"
