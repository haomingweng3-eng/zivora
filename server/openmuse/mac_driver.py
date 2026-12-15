"""Private client for the pinned DeepSeek Harness macOS helper (MIT).

No app enumeration, credential handling or global key events are exposed to the model.
Each session owns its Unix socket and its DSH application and snapshot handles.
"""
from __future__ import annotations

import asyncio
import json
import os
import secrets
import sys
import tempfile
from pathlib import Path

REVISION = "5cbf6b8d614020bb10f4c1343b0f26c61a40767f"
BINARY = Path(__file__).resolve().parents[2] / ".orca" / "cua" / REVISION / "dsh-cua-native"
CONFIG = {
    "maxRequestBytes": 1 << 20, "maxResponseBytes": 32 << 20,
    "axTimeoutMs": 5000, "textEventIntervalMs": 0.25, "maxClickHoldMs": 1000,
    "screenshotTimeoutMs": 5500, "timeoutMs": 15000, "graceMs": 3000,
    "recentActivityWindowMs": 30000,
}


def installed() -> bool:
    return (sys.platform == "darwin" and os.getenv("ZIVORA_DESKTOP") == "1"
            and os.getenv("OPENMUSE_NODE") == "local" and os.access(BINARY, os.X_OK))


class NativeFailure(Exception):
    """Only relay upstream error codes. Diagnostic text may contain window contents."""


class MacDriver:
    def __init__(self):
        self.directory = tempfile.TemporaryDirectory(prefix="ziv-", dir="/tmp")
        self.writer = self.process = None

    async def __aenter__(self):
        key = secrets.token_hex(32)
        base = Path(self.directory.name) / key
        try:
            async with asyncio.timeout(12):
                self.process = await asyncio.create_subprocess_exec(
                    str(BINARY), "--serve", "--runtime-key", key,
                    "--runtime-directory", self.directory.name, "--startup-timeout-ms", "10000",
                    stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.DEVNULL,
                    env={k: os.environ[k] for k in ("PATH", "HOME", "TMPDIR", "LANG", "USER") if k in os.environ},
                )
                while not base.with_suffix(".ready").exists():
                    if self.process.returncode is not None:
                        raise NativeFailure("HELPER_EXIT")
                    await asyncio.sleep(0.04)
                self.reader, self.writer = await asyncio.open_unix_connection(
                    base.with_suffix(".sock"), limit=CONFIG["maxResponseBytes"] + 1)
                frame = await self._exchange({"type": "hello", "protocol": 1, "runtimeKey": key, "config": CONFIG})
                if (frame.get("type"), frame.get("runtimeKey"), frame.get("pid")) != ("ready", key, self.process.pid):
                    raise NativeFailure("INVALID_HANDSHAKE")
                return self
        except BaseException:
            await self.close()
            raise

    async def _exchange(self, packet):
        self.writer.write(json.dumps(packet, ensure_ascii=False, allow_nan=False).encode() + b"\n")
        await self.writer.drain()
        while True:
            line = await self.reader.readline()
            if not line:
                raise NativeFailure("HELPER_DISCONNECTED")
            frame = json.loads(line)
            if frame.get("type") != "diagnostic":
                return frame

    async def call(self, method, **params):
        token = secrets.token_hex(12)
        async with asyncio.timeout(19):
            frame = await self._exchange({"id": token, "method": method, "params": params})
            if frame.get("id") != token:
                raise NativeFailure("RESPONSE_MISMATCH")
            if "error" in frame:
                raise NativeFailure(frame["error"]["code"])
            return frame["result"]

    async def close(self):
        if self.writer:
            self.writer.close()
        if self.process and self.process.returncode is None:
            try:
                await asyncio.wait_for(self.process.wait(), 1.5)
            except TimeoutError:
                if self.process.returncode is None:
                    self.process.terminate()
                await self.process.wait()
        self.directory.cleanup()

    async def __aexit__(self, *_):
        await self.close()
