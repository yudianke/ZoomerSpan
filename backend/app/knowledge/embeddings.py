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
    """Any OpenAI-compatible /v1/embeddings endpoint: OpenAI itself, or a local Ollama / LM Studio / llama.cpp
    server via `base_url`. `name` keys the stored vectors, so switching provider/model re-embeds."""
    def __init__(self, model: str | None = None, raw_dir: Path | None = None, client=None,
                 base_url: str | None = None, api_key: str | None = None):
        self.model = model or os.getenv("EMBEDDING_MODEL") or os.getenv("OPENAI_EMBEDDING_MODEL") or DEFAULT_OPENAI_MODEL
        self.base_url, self.api_key = base_url, api_key
        host = re.sub(r"^https?://", "", base_url).split("/")[0] if base_url else ""
        self.name = f"{self.model}@{host}" if host else self.model
        self.raw_dir = Path(os.getenv("KG_RAW_DIR") or raw_dir or RAW_DIR)
        self._client = client

    def _get_client(self):
        if self._client is None:
            from openai import OpenAI
            kwargs = {"base_url": self.base_url} if self.base_url else {}
            if self.api_key:
                kwargs["api_key"] = self.api_key
            elif self.base_url:
                kwargs["api_key"] = "not-needed"  # local servers ignore it; the SDK refuses an empty key
            self._client = OpenAI(timeout=float(os.getenv("AGENT_TIMEOUT_SECONDS", "90")), max_retries=1, **kwargs)
        return self._client

    def embed(self, texts):
        out = []
        for start in range(0, len(texts), BATCH):
            batch = texts[start:start + BATCH]
            t0 = time.time()
            response = self._get_client().embeddings.create(model=self.model, input=batch)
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
    """Pick the embedding provider from the environment; None means keyword-only (BM25) retrieval.

    1. EMBEDDING_BASE_URL set (+ EMBEDDING_MODEL, optional EMBEDDING_API_KEY): any OpenAI-compatible server,
       e.g. local Ollama (http://localhost:11434/v1), LM Studio (http://localhost:1234/v1), llama.cpp. Any APP_MODE.
    2. EMBEDDING_API_KEY alone: OpenAI (or a gateway the SDK's default base reaches) with that key.
    3. APP_MODE=live and OPENAI_API_KEY: OpenAI, model from EMBEDDING_MODEL / OPENAI_EMBEDDING_MODEL.
    """
    base, key = os.getenv("EMBEDDING_BASE_URL") or None, os.getenv("EMBEDDING_API_KEY") or None
    if base:
        return OpenAIEmbedder(base_url=base, api_key=key)
    if key:
        return OpenAIEmbedder(api_key=key)
    mode = getattr(settings, "app_mode", os.getenv("APP_MODE", "demo"))
    if mode == "live" and os.getenv("OPENAI_API_KEY"):
        return OpenAIEmbedder()
    return None
