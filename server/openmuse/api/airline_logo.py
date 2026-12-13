"""航司标识（本地生成，不依赖外网图片）。

原版的 flights 卡片用 images.kiwi.com 的航司 logo，但那个域名在我们环境里
返回 303 且 0 字节 —— 官方渲染器只能显示白块。

这里用两字母 IATA 代码生成 SVG：稳定、离线可用、无外部依赖。
"""
from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import Response

router = APIRouter(prefix="/api")

# 已知航司的品牌色（按 IATA 代码）；未知代码用名称哈希取色
BRAND = {
    "CA": "#c8102e", "MU": "#003a70", "CZ": "#005eb8", "HU": "#e60012",
    "MF": "#004a99", "3U": "#e2231a", "ZH": "#00539f", "SC": "#00559a",
    "FM": "#1a4b8c", "KN": "#d71920", "HO": "#e2231a", "GS": "#0057a0",
    "JD": "#00a0e9", "9C": "#f7941d", "G5": "#e60012", "PN": "#00539f",
    "AA": "#0078d2", "UA": "#002244", "DL": "#003366", "BA": "#075aaa",
    "LH": "#05164d", "AF": "#002157", "JL": "#b00c1d", "NH": "#13448f",
    "SQ": "#f0a90a", "CX": "#006564", "EK": "#d71921", "QR": "#5c0632",
}

PALETTE = ("#c8102e", "#003a70", "#005eb8", "#e60012", "#004a99", "#00539f",
           "#1a4b8c", "#006564", "#5c0632", "#13448f", "#b00c1d", "#f0a90a")


def _color_for(code: str) -> str:
    if code in BRAND:
        return BRAND[code]
    return PALETTE[sum(ord(c) for c in code) % len(PALETTE)]


@router.get("/airline-logo/{code}.svg")
async def airline_logo(code: str):
    iata = "".join(ch for ch in (code or "").upper() if ch.isalnum())[:2] or "??"
    fill = _color_for(iata)
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64">
  <rect width="64" height="64" rx="14" fill="{fill}"/>
  <text x="32" y="41" text-anchor="middle" font-family="-apple-system,Segoe UI,Roboto,sans-serif"
        font-size="26" font-weight="600" fill="#ffffff">{iata}</text>
</svg>'''
    return Response(content=svg, media_type="image/svg+xml",
                    headers={"Cache-Control": "public, max-age=86400"})
