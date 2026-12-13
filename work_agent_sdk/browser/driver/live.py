from __future__ import annotations

import asyncio
import base64
import contextlib
import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any

from work_agent_sdk.browser.driver.images import image_format, png_size

if TYPE_CHECKING:
    from work_agent_sdk.browser.driver.contexts import BrowserContext
    from work_agent_sdk.browser.driver.pages import Tab

logger = logging.getLogger("work_agent_sdk")

# When following the current tab, how often to check whether the tab has changed
FOLLOW_CHECK = 0.3


@dataclass
class BrowserFrame:
    image: bytes
    width: int
    height: int
    viewport_width: int
    viewport_height: int
    tab_id: str
    url: str
    title: str
    cursor: tuple[float, float, int, int] | None = None


def jpeg_size(data: bytes) -> tuple[int, int]:
    index = 2
    while index + 9 < len(data):
        if data[index] != 0xFF:
            index += 1
            continue

        marker = data[index + 1]
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            index += 2
            continue

        length = int.from_bytes(data[index + 2 : index + 4], "big")

        if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            height = int.from_bytes(data[index + 5 : index + 7], "big")
            width = int.from_bytes(data[index + 7 : index + 9], "big")
            return width, height

        index += 2 + length

    return 0, 0


class Screencast:
    def __init__(self, tab: Tab, *, max_size: tuple[int, int], quality: int, max_fps: float) -> None:
        self.tab = tab
        self.max_size = max_size
        self.quality = quality
        self.image_format = image_format()
        self.interval = 1 / max(0.1, max_fps)
        self.watchers: set[asyncio.Queue] = set()
        self.last: BrowserFrame | None = None
        self._cdp: Any = None
        self._last_ack = 0.0
        self._title = ""
        self._title_url = ""

    async def subscribe(self) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(maxsize=1)
        if self.last is not None:
            queue.put_nowait(self.last)

        self.watchers.add(queue)

        try:
            if self._cdp is None:
                await self._start()
        except BaseException:
            self.watchers.discard(queue)
            raise

        return queue

    async def unsubscribe(self, queue: asyncio.Queue) -> None:
        self.watchers.discard(queue)
        if not self.watchers:
            await self.stop()

    async def _start(self) -> None:
        page = self.tab.page
        cdp = await page.context.new_cdp_session(page)
        cdp.on("Page.screencastFrame", lambda params: asyncio.ensure_future(self._on_frame(params)))
        try:
            await cdp.send(
                "Page.startScreencast",
                {
                    "format": self.image_format,
                    **({"quality": self.quality} if self.image_format == "jpeg" else {}),
                    "maxWidth": self.max_size[0],
                    "maxHeight": self.max_size[1],
                },
            )
        except BaseException:
            with contextlib.suppress(Exception):
                await cdp.detach()
            raise
        self._cdp = cdp

    async def stop(self) -> None:
        cdp, self._cdp = self._cdp, None
        if cdp is None:
            return

        with contextlib.suppress(Exception):
            await cdp.send("Page.stopScreencast")
        with contextlib.suppress(Exception):
            await cdp.detach()

    def note_pointer(self, x: float, y: float, *, clicked: bool = False) -> None:
        frame = self.last
        if frame is None or frame.url != self.tab.page.url or not frame.viewport_width or not frame.viewport_height:
            return
        _, _, seq, clicks = frame.cursor or (0, 0, 0, 0)
        self._publish(replace(frame, cursor=(x / frame.viewport_width, y / frame.viewport_height, seq + 1, clicks + clicked)))

    def _publish(self, frame: BrowserFrame) -> None:
        self.last = frame
        for queue in self.watchers:
            if queue.full():
                queue.get_nowait()
            queue.put_nowait(frame)

    async def _on_frame(self, params: dict[str, Any]) -> None:
        cdp = self._cdp
        if cdp is None:
            return

        try:
            image = base64.b64decode(params["data"])
            width, height = png_size(image) if self.image_format == "png" else jpeg_size(image)
            metadata = params.get("metadata") or {}
            page = self.tab.page
            url = page.url
            if url != self._title_url:
                self._title_url = url
                with contextlib.suppress(Exception):
                    self._title = (await asyncio.wait_for(page.title(), 2))[:300]

            cursor = self.last.cursor if self.last and self.last.url == url else None
            self._publish(BrowserFrame(
                image=image,
                width=width,
                height=height,
                viewport_width=round(metadata.get("deviceWidth") or 0),
                viewport_height=round(metadata.get("deviceHeight") or 0),
                tab_id=self.tab.id,
                url=url,
                title=self._title,
                cursor=cursor,
            ))
        except Exception as error:
            logger.debug("Failed to process frame: %s", error)

        loop = asyncio.get_running_loop()
        delay = self._last_ack + self.interval - loop.time()
        if delay > 0:
            await asyncio.sleep(delay)

        self._last_ack = loop.time()

        with contextlib.suppress(Exception):
            await cdp.send("Page.screencastFrameAck", {"sessionId": params.get("sessionId")})


async def follow(
    context: BrowserContext, owner: str, *, max_size: tuple[int, int], quality: int, max_fps: float
) -> AsyncIterator[BrowserFrame]:
    current: Tab | None = None
    cast: Screencast | None = None
    queue: asyncio.Queue | None = None
    retried_tab: str | None = None
    try:
        while True:
            if context.shared is not None and not context.shared.browser.is_connected():
                raise ConnectionError("The browser process disconnected")
            tab = context.active.get(owner)
            if tab is not None and tab.page.is_closed():
                tab = None

            if tab is not current:
                if cast is not None and queue is not None:
                    await cast.unsubscribe(queue)

                current, cast, queue = tab, None, None
                if tab is not None:
                    cast = context.screencasts.get(tab.id)
                    if cast is None:
                        cast = Screencast(tab, max_size=max_size, quality=quality, max_fps=max_fps)
                        context.screencasts[tab.id] = cast
                    try:
                        queue = await cast.subscribe()
                    except Exception as error:
                        if tab.page.is_closed() or context.active.get(owner) is not tab:
                            current = None
                            continue
                        if retried_tab != tab.id and "Not attached to an active page" in str(error):
                            retried_tab = tab.id
                            current = None
                            await asyncio.sleep(FOLLOW_CHECK)
                            continue
                        raise
                    retried_tab = None

            if queue is None:
                await asyncio.sleep(FOLLOW_CHECK)
                continue

            try:
                frame = await asyncio.wait_for(queue.get(), FOLLOW_CHECK)
            except TimeoutError:
                continue

            yield frame
    finally:
        if cast is not None and queue is not None:
            with contextlib.suppress(Exception):
                await cast.unsubscribe(queue)
