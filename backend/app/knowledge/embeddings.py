"""Configurable embedding providers.

- `hashing`: local, deterministic signed feature-hashing of unigrams+bigrams (512 dims). It is LEXICAL, not semantic;
  it is labeled as such everywhere and exists so retrieval works without external providers.
- `openai`: OpenAI embeddings API (requires OPENAI_API_KEY and llm_allow_confidential for account data).
"""
from __future__ import annotations

import hashlib
import math
import re
from typing import Protocol

import httpx

from app.core.config import get_settings

_TOKEN = re.compile(r"[a-z0-9]+")
_STOP = set("a an the and or of to in on for with by from at as is are was were be been this that these those it its their our we you".split())


class EmbeddingProvider(Protocol):
    name: str
    semantic: bool

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class HashingEmbedding:
    name = "hashing-512-v1"
    semantic = False
    dims = 512

    def _vec(self, text: str) -> list[float]:
        toks = [t for t in _TOKEN.findall(text.lower()) if t not in _STOP]
        feats = toks + [f"{a}_{b}" for a, b in zip(toks, toks[1:])]
        v = [0.0] * self.dims
        for f in feats:
            h = int.from_bytes(hashlib.blake2b(f.encode(), digest_size=8).digest(), "big")
            idx, sign = h % self.dims, 1.0 if (h >> 63) & 1 else -1.0
            v[idx] += sign * (1.0 if "_" not in f else 0.5)
        n = math.sqrt(sum(x * x for x in v))
        return [x / n for x in v] if n else v

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._vec(t) for t in texts]


class OpenAIEmbedding:
    semantic = True

    def __init__(self, model: str, api_key: str, base_url: str = "https://api.openai.com/v1", client: httpx.Client | None = None):
        self.name = f"openai:{model}"
        self.model, self.api_key, self.base_url = model, api_key, base_url
        self.client = client or httpx.Client(timeout=30)

    def embed(self, texts: list[str]) -> list[list[float]]:
        r = self.client.post(f"{self.base_url}/embeddings", headers={"Authorization": f"Bearer {self.api_key}"},
                             json={"model": self.model, "input": [t[:8000] for t in texts]})
        r.raise_for_status()
        return [d["embedding"] for d in sorted(r.json()["data"], key=lambda d: d["index"])]


def get_embedder() -> EmbeddingProvider:
    s = get_settings()
    if s.embedding_provider == "openai" and s.openai_api_key and s.llm_allow_confidential:
        return OpenAIEmbedding(s.embedding_model, s.openai_api_key)
    return HashingEmbedding()


def cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0
