"""One-time, path-bound read access to a file on the Mac running Orca."""
from __future__ import annotations

import asyncio
import os
import stat
import sys
from pathlib import Path

from work_agent_sdk import ToolError, tool

from openmuse.document_tools import document_text
from openmuse.policy import bound_approval

MAX_LOCAL_BYTES = 8 * 1024 * 1024


def _read_file(path: Path) -> bytes:
    # macOS exposes /tmp and /var as system symlinks. Open the approved path
    # component by component so user-controlled symlinks cannot redirect it.
    base = Path("/private") if path.parts[1] in {"tmp", "var", "etc"} else Path("/")
    directory = os.open(base, os.O_DIRECTORY)
    try:
        for part in path.parts[1:-1]:
            child = os.open(part, os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory)
            os.close(directory)
            directory = child
        fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_LOCAL_BYTES:
                raise ValueError("请选择 8 MB 以内的普通文件。")
            data = stream.read(MAX_LOCAL_BYTES + 1)
            if len(data) > MAX_LOCAL_BYTES:
                raise ValueError("请选择 8 MB 以内的普通文件。")
            return data
    finally:
        os.close(directory)


@tool(description="Ask for one-time permission to read an exact Mac file path supplied by the user. Supports UTF-8 text, PDF and DOCX. Use only when the user asks to read that local file. Never use Shell or desktop automation to bypass this approval.")
async def read_mac_file(ctx, path: str) -> str:
    from openmuse.agent import user_of

    user = await user_of(ctx)
    if sys.platform != "darwin" or user is None or ctx.session_id != ctx.root_id or getattr(ctx.turn, "source", "") != "user":
        raise ToolError("请在当前对话中发起 Mac 文件读取。", code="local_file_unavailable")
    file = Path(path).expanduser()
    if not file.is_absolute() or len(file.parts) < 2 or ".." in file.parts:
        raise ToolError("需要一个明确的 Mac 文件路径。", code="invalid_path")

    answer = await bound_approval(
        ctx, user.id, title="允许读取 Mac 上的文件？",
        detail={"文件": str(file), "访问范围": "仅本次读取此文件，内容会用于当前对话。"},
        resource={"kind": "mac_file", "path": str(file)},
    )
    if not answer.approved:
        raise ToolError("你已拒绝读取该文件。", code="approval_denied")
    try:
        data = await asyncio.to_thread(_read_file, file)
        return await asyncio.to_thread(document_text, data, file.name)
    except (OSError, ValueError) as error:
        raise ToolError("无法读取这个文件。请核对路径、文件类型和 Mac 的访问权限。", code="local_file_read_failed") from error
