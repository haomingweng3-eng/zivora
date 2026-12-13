"""Explicit image-format fallback for runtimes with a broken JPEG encoder."""
import os
import struct


def image_format() -> str:
    value = os.environ.get("WORK_AGENT_BROWSER_IMAGE_FORMAT", "jpeg").lower()
    if value not in ("jpeg", "png"):
        raise ValueError("WORK_AGENT_BROWSER_IMAGE_FORMAT must be jpeg or png")
    return value


def screenshot_options(quality: int) -> dict:
    value = image_format()
    return {"type": value, **({"quality": quality} if value == "jpeg" else {})}


def png_size(data: bytes) -> tuple[int, int]:
    if len(data) < 24 or not data.startswith(b"\x89PNG\r\n\x1a\n") or data[12:16] != b"IHDR":
        raise ValueError("Invalid PNG frame")
    return struct.unpack(">II", data[16:24])
