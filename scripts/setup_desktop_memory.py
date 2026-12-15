"""Opt in with the desktop's Python: python scripts/setup_desktop_memory.py [--data-dir ...]."""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
from openmuse.semantic_memory import ASSETS, LIB, MODEL_URL, _encoder, verified


def main():
    parser = argparse.ArgumentParser(description="Install local Chinese memory retrieval for this desktop checkout.")
    parser.add_argument("--data-dir", type=Path, default=os.getenv("OPENMUSE_DATA_DIR", "~/.zivora/local"))
    root = parser.parse_args().data_dir.expanduser() / "semantic"
    root.mkdir(parents=True, exist_ok=True)
    for file, digest in ASSETS.items():
        dest = root / Path(file).name
        if verified(dest, digest):
            continue
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            path = Path(tmp) / dest.name
            with urllib.request.urlopen(f"{MODEL_URL}/{file}", timeout=90) as response, path.open("wb") as out:
                shutil.copyfileobj(response, out)
            if not verified(path, digest):
                raise SystemExit(f"Checksum failed: {file}")
            path.replace(dest)

    if not LIB.is_dir():
        LIB.parent.mkdir(parents=True, exist_ok=True)
        installer = (["uv", "pip", "install", "--python", sys.executable] if shutil.which("uv")
                     else [sys.executable, "-m", "pip", "install"])
        with tempfile.TemporaryDirectory(dir=LIB.parent) as tmp:
            dest = Path(tmp) / "lib"
            subprocess.run([*installer, "--target", str(dest), "--only-binary", ":all:",
                            "numpy>=2,<3", "onnxruntime==1.32.0", "tokenizers==0.23.3"], check=True)
            dest.rename(LIB)
    encoder = _encoder(root)
    if not encoder or encoder(["桌面记忆"]).shape != (1, 512):
        raise SystemExit("Could not start the local model.")
    print("Local memory retrieval ready. Restart the desktop with the same Python and data directory.")


if __name__ == "__main__":
    main()
