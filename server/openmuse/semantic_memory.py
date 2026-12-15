"""Optional CPU-only recall for the desktop. No network or model downloads at runtime."""
from __future__ import annotations

import hashlib
import logging
import os
import sys
import threading
from functools import lru_cache
from pathlib import Path

MODEL_URL = "https://huggingface.co/Xenova/bge-small-zh-v1.5/resolve/75c43b069aac4d136ba6bc1122f995fedcfd2781"
ASSETS = {
    "onnx/model_int8.onnx": "b9837c19ce154ff0726d398ee77abbc03a7faf0476c6f93016c84e531be7ebb5",
    "tokenizer.json": "48cea5d44424912a6fd1ea647bf4fe50b55ab8b1e5879c3275f80e339e8fae26",
}
MODEL_TAG = "bge-small-zh-v1.5-int8-75c43b0-cls"
LIB = Path(__file__).resolve().parents[2] / ".orca" / ("semantic-" + sys.implementation.cache_tag)
_lock = threading.Lock()
log = logging.getLogger(__name__)


def verified(path: Path, digest: str) -> bool:
    if not path.is_file():
        return False
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() == digest


@lru_cache(maxsize=1)
def _encoder(root: Path):
    if not root.is_dir():
        return None
    try:
        if not all(verified(root / Path(file).name, digest) for file, digest in ASSETS.items()):
            log.warning("Desktop memory model missing or incomplete. Using lexical recall.")
            return None
        # Optional wheels live in the checkout, never in a user-writable chat workspace.
        if LIB.is_dir() and str(LIB) not in sys.path:
            sys.path.append(str(LIB))
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer

        tokenizer = Tokenizer.from_file(str(root / "tokenizer.json"))
        tokenizer.enable_truncation(max_length=512)
        tokenizer.enable_padding()
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        model = ort.InferenceSession(str(root / "model_int8.onnx"), options, providers=["CPUExecutionProvider"])

        def encode(texts: list[str]):
            batch = tokenizer.encode_batch(texts)
            inputs = {name: np.array([getattr(entry, attr) for entry in batch], dtype=np.int64)
                      for name, attr in (("input_ids", "ids"), ("attention_mask", "attention_mask"),
                                         ("token_type_ids", "type_ids"))}
            cls = model.run(["last_hidden_state"], inputs)[0][:, 0, :]
            return cls / np.maximum(np.linalg.norm(cls, axis=1, keepdims=True), 1e-12)

        return encode
    except Exception as exc:
        log.warning("Local memory model unavailable (%s). Using lexical recall.", type(exc).__name__)
        return None


def semantic_matches(state, user_id: int, bot_id: str | None, items: list[dict], query: str) -> dict[int, float]:
    """Return only confident matches among the caller's already visible, unshadowed facts."""
    if not query.strip() or not items or os.environ.get("ZIVORA_DESKTOP") != "1":
        return {}
    with _lock:
        encode = _encoder(state.settings.data_dir / "semantic")
        if encode is None:
            return {}
        import numpy as np

        db = state.db
        vectors = db.memory_vectors(user_id, bot_id, MODEL_TAG)
        missing = [entry for entry in items if entry["revision"] not in vectors]
        # Bound cold-start work. Later turns pick up the remaining older records.
        pending = sorted(missing, key=lambda m: m["revision"], reverse=True)[:64]
        for start in range(0, len(pending), 8):
            group = pending[start:start+8]
            batch = encode([m["key"] + "：" + m["value"] for m in group])
            rows = []
            for entry, vector in zip(group, batch):
                data = vector.astype("<f4", copy=False).tobytes()
                scope = bot_id if entry["scope"] == "bot" else ""
                vectors[entry["revision"]] = data
                rows.append((scope, entry["revision"], data))
            db.store_memory_vectors(user_id, MODEL_TAG, rows)

        ids = [m["revision"] for m in items if m["revision"] in vectors]
        if not ids:
            return {}
        matrix = np.frombuffer(b"".join(vectors[r] for r in ids), dtype="<f4").reshape(len(ids), 512)
        scores = matrix @ encode([query])[0]
        # Absolute similarity alone promotes unrelated memories on broad queries.
        # Require either a clear lead or strong similarity, and never expand the context
        # with a long tail of weak matches.
        best = scores.argsort()[::-1][:3]
        if scores[best[0]] < .54 and (scores[best[0]] < .48 or len(best) < 2
                                    or scores[best[0]] - scores[best[1]] < .05):
            return {}
        return {ids[i]: float(scores[i]) for i in best[:2]
                if i == best[0] or scores[i] >= max(.54, scores[best[0]] - .045)}
