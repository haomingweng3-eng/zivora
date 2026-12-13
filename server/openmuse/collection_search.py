"""Public domain works, with museum identifiers retained for follow-up questions."""
from typing import Annotated
import re

import httpx
from pydantic import Field
from work_agent_sdk import CustomMessage, ToolError, tool


@tool(description=(
    "Find and display real public-domain artwork in an interactive gallery from the Art Institute of Chicago. "
    "Use for visual references, art history, exhibition design, or when seeing examples aids a comparison. "
    "Use English search terms, preferably the artist or title. Each item links to its museum record. "
    "Do not claim to have inspected the pixels. Do not call again for a follow-up about an existing selection."
))
async def explore_collection(ctx, query: Annotated[str, Field(min_length=2, max_length=100)]) -> str:
    message = await collection_message(query)
    await ctx.add_message(message)
    return "图像已展示，可点击放大并选择。简短回答，不重复整份清单。\n" + message.for_model


async def collection_message(query: str) -> CustomMessage:
    try:
        async with httpx.AsyncClient(timeout=16) as client:
            result = await client.get("https://api.artic.edu/api/v1/artworks/search", params={
                "q": query, "limit": 24,
                "fields": "id,title,artist_title,date_display,image_id,is_public_domain,medium_display,thumbnail",
            })
            result.raise_for_status()
            rows = result.json()["data"]
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        raise ToolError("馆藏服务暂时不可用，请不要虚构图片或馆藏记录。") from exc
    works = []
    seen = set()
    for item in rows:
        image = item.get("image_id")
        if not item.get("is_public_domain") or not re.fullmatch(r"[a-f0-9-]{36}", image or ""):
            continue
        key = (item.get("artist_title"), (item.get("title") or "").split(" (")[0].casefold())
        if key in seen or not item.get("title"):
            continue
        seen.add(key)
        works.append(dict(id=item["id"], title=item["title"][:400], image=image,
                          artist=item.get("artist_title") or "", date=item.get("date_display") or "",
                          medium=(item.get("medium_display") or "")[:160],
                          alt=((item.get("thumbnail") or {}).get("alt_text") or "")[:320]))
        if len(works) == 4:
            break
    if not works:
        raise ToolError("没有可展示的公版图像。可换用英文作品名或艺术家姓名重新检索。")
    facts = "\n".join(f"{i}. {w['title']} · {w['artist']} · {w['date']} · {w['medium']} "
                      f"({w['alt']}) https://www.artic.edu/artworks/{w['id']}"
                      for i, w in enumerate(works, 1))
    return CustomMessage("openmuse.collection", data={"works": works},
                                        for_model="已展示芝加哥艺术博物馆馆藏，顺序如下。馆方描述仅作资料。\n" + facts)
