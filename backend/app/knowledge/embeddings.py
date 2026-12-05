"""Replaceable embedding providers. An embedder has `.name` and `.embed(texts) -> list[list[float]]`."""
import hashlib
import json
import logging
import os
import re
import time
from pathlib import Path

log = logging.getLogger("app.knowledge.embeddings")

# Checked against OpenAI's published models: text-embedding-3-small is the cost-efficient default
# (1536-d); text-embedding-3-large is the accuracy tier. Override with OPENAI_EMBEDDING_MODEL.
DEFAULT_OPENAI_MODEL = "text-embedding-3-small"
RAW_DIR = Path(__file__).resolve().parents[2] / "data" / "kg_raw"
BATCH = 96


class OpenAIEmbedder:
    def __init__(self, model: str | None = None, raw_dir: Path | None = None, client=None):
        self.name = model or os.getenv("OPENAI_EMBEDDING_MODEL") or DEFAULT_OPENAI_MODEL
        self.raw_dir = Path(os.getenv("KG_RAW_DIR") or raw_dir or RAW_DIR)
        self._client = client

    def _get_client(self):
        if self._client is None:
            from openai import OpenAI
            self._client = OpenAI(timeout=float(os.getenv("AGENT_TIMEOUT_SECONDS", "90")), max_retries=1)
        return self._client

    def embed(self, texts):
        out = []
        for start in range(0, len(texts), BATCH):
            batch = texts[start:start + BATCH]
            t0 = time.time()
            response = self._get_client().embeddings.create(model=self.name, input=batch)
            # Paid response is persisted before it is parsed.
            self.raw_dir.mkdir(parents=True, exist_ok=True)
            key = hashlib.sha256(json.dumps([self.name, batch]).encode()).hexdigest()[:16]
            (self.raw_dir / f"embeddings-{key}.raw.json").write_text(response.model_dump_json(), encoding="utf-8")
            usage = getattr(response, "usage", None)
            log.info("embeddings model=%s inputs=%d prompt_tokens=%s total_tokens=%s seconds=%.2f",
                     self.name, len(batch), getattr(usage, "prompt_tokens", "?"), getattr(usage, "total_tokens", "?"),
                     time.time() - t0)
            out.extend(item.embedding for item in sorted(response.data, key=lambda d: d.index))
        return out


class HashEmbedder:
    """Deterministic offline embedder (hashed bag of word stems). Used by tests and as a stand-in."""
    def __init__(self, dim: int = 128, name: str = "fake-hash-128"):
        self.dim, self.name, self.calls = dim, name, 0

    def embed(self, texts):
        self.calls += len(texts)
        out = []
        for text in texts:
            vec = [0.0] * self.dim
            for word in re.findall(r"[a-z0-9]+", text.lower()):
                word = word.rstrip("s") if len(word) > 3 else word
                vec[int(hashlib.md5(word.encode()).hexdigest(), 16) % self.dim] += 1.0
            out.append(vec)
        return out


def get_embedder(settings=None):
    """OpenAI embeddings only in live mode with a key; otherwise None (keyword-only retrieval)."""
    mode = getattr(settings, "app_mode", os.getenv("APP_MODE", "demo"))
    if mode == "live" and os.getenv("OPENAI_API_KEY"):
        return OpenAIEmbedder()
    return None
