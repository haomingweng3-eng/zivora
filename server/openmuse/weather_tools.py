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
    days = []
    for i, day in enumerate(daily.get("time") or []):
        code = int((daily.get("weather_code") or [0])[i])
        precip = float((daily.get("precipitation_probability_max") or [0])[i] or 0) / 100
        days.append({
            "date": day,
            "condition": condition(code)[0],
            "max_c": float((daily.get("temperature_2m_max") or [0])[i]),
            "min_c": float((daily.get("temperature_2m_min") or [0])[i]),
            "precip_chance": precip,
            "precip_type": "rain" if precip >= 0.3 else "clear",
            "precip_mm": daily["precipitation_sum"][i],
            "snow_mm": daily["snowfall_sum"][i] * 10,
            "sunrise_ms": _ms((daily.get("sunrise") or [""])[i], tz) if daily.get("sunrise") else None,
            "sunset_ms": _ms((daily.get("sunset") or [""])[i], tz) if daily.get("sunset") else None,
        })
    hours = []
    for i, hour in enumerate(hourly.get("time") or []):
        hours.append({
            "start_ms": _ms(hour, tz),
            "condition": condition(int((hourly.get("weather_code") or [0])[i]))[0],
            "temperature_c": float((hourly.get("temperature_2m") or [0])[i]),
            "daylight": bool(hourly["is_day"][i]),
            "precip_chance": float((hourly.get("precipitation_probability") or [0])[i] or 0) / 100,
            "precip_type": "rain" if float((hourly.get("precipitation_probability") or [0])[i] or 0) >= 30 else "clear",
            "snow_mm": hourly["snowfall"][i] * 10,
        })
    if day_offset >= len(days):
        raise ToolError("目标日期暂无预报", code="bad_weather")
    selected = days[day_offset]
    date = selected["date"]
    forecast = (f"{location} {date}，{selected['min_c']:g}–{selected['max_c']:g}°C，"
                f"预计降水 {selected['precip_mm']:g} 毫米。")
    periods = []
    for start, end in [(0, 6), (6, 12), (12, 18), (18, 24)]:
        values = [prob for stamp, prob in zip(hourly.get("time") or [], hourly.get("precipitation_probability") or [])
                  if stamp.startswith(date) and start <= int(stamp[11:13]) < end and prob is not None]
        if values:
            periods.append(f"{start}–{end}时最高降水概率{max(values)}%")
    facts = forecast + ("当地时间：" + "，".join(periods) + "。" if periods else "")
    # Native weather requires a complete current observation, even for future dates.
    # Keep the requested forecast visible without manufacturing a zero or sunshine.
    now_code = current.get("weather_code")
    reading = current.get("temperature_2m")
    if now_code not in WMO or reading is None or current.get("is_day") is None:
        codes = daily.get("weather_code") or []
        outlook = WMO.get(codes[day_offset]) if day_offset < len(codes) else None
        detail = f"预计{outlook[1]}。" if outlook else ""
        content = f"{facts}{detail}当前实况不完整。来源：Open-Meteo"
        await ctx.add_message(CustomMessage("openmuse.weather_summary", data={"content": content}, for_model=content))
        return content + "。已展示文字预报，不要推测实况。"

    code_name, code_zh = condition(now_code)
    temp = float(reading)
    summary = forecast if day_offset else f"{location}现在 {round(temp)}°C，{code_zh}。"
    if not day_offset:
        facts = summary + facts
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
            days=days,
            hours=hours,
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ToolError(f"天气数据不完整：{exc}", code="bad_weather") from None
    weather = payload["cards"]["items"][0]["card"]["weather"]
    weather["attributionUrl"] = "https://open-meteo.com/"
    weather["current"]["daylight"] = bool(current["is_day"])
    await ctx.add_message(CustomMessage("openmuse.richcard", data=payload, for_model=facts))
    return facts + "。已展示天气卡。根据所问日期和时段直接给出建议，勿混用当前天气。"
