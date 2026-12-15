"""Bind public image references to real search results before an offline Page is delivered."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import io
import re
import urllib.parse
from pathlib import Path
from typing import Annotated

import httpx
from PIL import Image
from pydantic import Field
from work_agent_sdk import ToolError, ToolResult, ViewImage
from work_agent_sdk.core.messages import MediaPart, TextPart

from openmuse.state import app_state

REF = re.compile(r"\bcommons:\d{1,12}\b")
MAX_BYTES = 2_500_000
MAX_IMAGES = 12
IMAGE_HOSTS = {"thumb.wikimedia.org", "upload.wikimedia.org"}


def _asset(digest: str) -> Path:
    if not re.fullmatch("[0-9a-f]{64}", digest):
        raise ValueError("Invalid media digest")
    return app_state().settings.data_dir / "page-media" / digest


def _checked_image(blob: bytes) -> str:
    with Image.open(io.BytesIO(blob), formats=("JPEG", "PNG", "WEBP")) as im:
        if im.width * im.height > 12_000_000:
            raise ValueError("Oversized image")
        mime = Image.MIME[im.format]
        im.verify()
    return mime


async def _download(client, info: dict) -> dict:
    url = urllib.parse.urlsplit(info["thumb_url"])
    if url.scheme != "https" or url.netloc not in IMAGE_HOSTS or not url.path.startswith("/wikipedia/commons/"):
        raise ValueError("Invalid thumbnail address")
    for attempt in range(2):
        data = bytearray()
        try:
            async with client.stream("GET", url._replace(query="", fragment="").geturl()) as response:
                response.raise_for_status()
                async for chunk in response.aiter_bytes(65536):
                    data.extend(chunk)
                    if len(data) > MAX_BYTES:
                        raise ValueError("Oversized thumbnail")
            break
        except httpx.TransportError:
            if attempt:
                raise
    mime = await asyncio.to_thread(_checked_image, data)
    digest = hashlib.sha256(data).hexdigest()
    path = _asset(digest)
    path.parent.mkdir(exist_ok=True)
    if not path.exists():
        path.write_bytes(data)
    return {**info, "digest": digest, "mime": mime, "size": len(data)}


def inline_media(media: dict) -> dict[str, str]:
    result = {}
    for ref, item in media.items():
        data = _asset(item["digest"]).read_bytes()
        result[ref] = "data:" + item["mime"] + ";base64," + base64.b64encode(data).decode()
    return result


def viewer_payload(page: dict) -> dict:
    media = {key: value for s in page["sections"] for key, value in s.get("media", {}).items()}
    return {**page, "images": inline_media(media)} if media else page


async def search_results(ctx) -> dict:
    available = {}
    for m in reversed(await ctx.session.history()):
        if getattr(m, "tool_name", None) in {"search_images", "view_image"} and not m.error and isinstance(m.data, dict):
            for image in m.data.get("commons", []):
                available.setdefault(image["ref"], image)
    return available


def _url_key(url: str):
    parts = urllib.parse.urlsplit(url)
    return parts.scheme, parts.netloc, urllib.parse.unquote(parts.path).replace(" ", "_")


async def matched_image(ctx, url: str) -> dict | None:
    if not url.startswith(("https://commons.wikimedia.org/", "https://thumb.wikimedia.org/",
                           "https://upload.wikimedia.org/")):
        return None
    key = _url_key(url)
    return next((item for item in (await search_results(ctx)).values()
                 if key in (_url_key(item["source_url"]), _url_key(item["thumb_url"]))), None)


class ResearchImage(ViewImage):
    def _describe(self, ctx):
        return super()._describe(ctx) + " Also accepts exact commons:ID references from search_images."

    async def _view(self, ctx, path: Annotated[str, Field(description="Workspace image path or search_images ref")]) -> ToolResult:
        if not REF.fullmatch(path):
            item = await matched_image(ctx, path)
            if not item:
                return await super()._view(ctx, path)
            path = item["ref"]
        if not ctx.model.accepts("image"):
            raise ToolError("Model does not accept images", code="unsupported")
        _, media = await bind_media(ctx, path, [])
        info = media[path]
        image = MediaPart.image_bytes(_asset(info["digest"]).read_bytes(), path=path)
        return ToolResult(content=[TextPart(text=f"{path} · {info['title']} · {info['license']}"), image],
                          data={"commons": [info]})


async def bind_media(ctx, source: str, sections: list[dict]) -> tuple[str, dict]:
    """Only resolve identifiers issued to this session or previously published in this Page."""
    if not REF.search(source) and ".wikimedia.org/" not in source:
        return source, {}
    available = await search_results(ctx)
    available.update({key: value for s in sections for key, value in s.get("media", {}).items()})
    for ref, item in available.items():
        source = source.replace(item["thumb_url"], ref)
    refs = list(dict.fromkeys(REF.findall(source)))
    if len(refs) > MAX_IMAGES:
        raise ToolError("At most 12 images per Page.", code="image_limit")
    unknown = [ref for ref in refs if ref not in available]
    if unknown:
        raise ToolError("Use exact search_images references. Unknown: " + ", ".join(unknown), code="image_unknown")
    result = {}
    pending = []
    for ref in refs:
        item = available[ref]
        if item.get("digest") and _asset(item["digest"]).is_file():
            result[ref] = item
        else:
            pending.append(ref)
    if pending:
        async with httpx.AsyncClient(timeout=15, follow_redirects=False, trust_env=False,
                                     headers={"User-Agent": "ZivoraDesktop/1.0 (+https://github.com/haomingweng3-eng/zivora)"},
                                     limits=httpx.Limits(max_connections=4)) as client:
            loaded = await asyncio.gather(*(_download(client, available[ref]) for ref in pending), return_exceptions=True)
        failed = []
        for ref, value in zip(pending, loaded):
            if isinstance(value, Exception):
                failed.append(ref)
            else:
                result[ref] = value
        if failed:
            raise ToolError("Replace unavailable thumbnails: " + ", ".join(failed), code="image_unavailable")
    if sum(item["size"] for item in result.values()) > 8_000_000:
        raise ToolError("Use fewer images to keep the Page under 8 MB of media.", code="image_limit")
    return source, {ref: result[ref] for ref in refs}
