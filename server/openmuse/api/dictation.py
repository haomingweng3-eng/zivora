from __future__ import annotations

import asyncio
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi import APIRouter, File, HTTPException, UploadFile

from openmuse.auth import CurrentUser
from openmuse.db import User

router = APIRouter(prefix="/api")
_slot = asyncio.Lock()
MAX_AUDIO_BYTES = 12 * 1024 * 1024


def _engine() -> tuple[Path, Path] | None:
    executable = os.environ.get("OPENMUSE_DICTATION_BIN")
    model = os.environ.get("OPENMUSE_DICTATION_MODEL")
    if not executable or not model:
        return None
    binary, weights = Path(executable).expanduser(), Path(model).expanduser()
    if not binary.is_file() or not os.access(binary, os.X_OK) or not weights.is_file():
        return None
    return binary.resolve(), weights.resolve()


@router.get("/dictation")
async def dictation_status(user: User = CurrentUser):
    return {"local": _engine() is not None}


@router.post("/dictation")
async def transcribe(audio: UploadFile = File(...), user: User = CurrentUser):
    engine = _engine()
    if engine is None:
        raise HTTPException(503, "本地转写未启用")
    if (audio.content_type or "").split(";", 1)[0] not in {"audio/webm", "audio/ogg", "audio/mp4", "audio/wav"}:
        raise HTTPException(415, "不支持的音频格式")
    data = await audio.read(MAX_AUDIO_BYTES + 1)
    if not data:
        raise HTTPException(400, "没有收到音频")
    if len(data) > MAX_AUDIO_BYTES:
        raise HTTPException(413, "这段录音太长，请分段输入")
    if _slot.locked():
        raise HTTPException(409, "上一段录音仍在转写")

    binary, weights = engine
    async with _slot:
        with TemporaryDirectory(prefix="orca-dictation-") as temporary:
            recording = Path(temporary) / "recording"
            recording.write_bytes(data)
            process = await asyncio.create_subprocess_exec(
                str(binary), str(recording), "--model", str(weights), "--language", "zh",
                "--device", "cpu", "--fp16", "False", "--threads", "4",
                "--temperature", "0", "--output_format", "txt", "--output_dir", temporary,
                stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
            )
            try:
                await asyncio.wait_for(process.wait(), timeout=45)
            except TimeoutError:
                raise HTTPException(504, "本地转写超时") from None
            finally:
                if process.returncode is None:
                    process.kill()
                    await process.wait()
            result = recording.with_suffix(".txt")
            if process.returncode or not result.is_file():
                raise HTTPException(502, "本地转写失败")
            return {"text": result.read_text(encoding="utf-8").strip()}
