"""Embedding backends. Production = Ollama (nomic-embed-text); tests = deterministic fake."""
from __future__ import annotations

import hashlib
import json
import re
import urllib.error
import urllib.request
from functools import lru_cache
from typing import List

import numpy as np

from .config import get_settings


class EmbeddingError(RuntimeError):
    pass


def _keep_alive(v: str):
    try:
        return int(v)
    except ValueError:
        return v


def to_bytes(vec: np.ndarray) -> bytes:
    return np.asarray(vec, dtype="<f4").tobytes()


def from_bytes(b) -> np.ndarray:
    return np.frombuffer(bytes(b), dtype="<f4")


def _unit(v: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(v)
    return (v / n).astype("<f4") if n > 0 else v.astype("<f4")


class OllamaEmbedder:
    def __init__(self, url: str, model: str, timeout: int = 180):
        self.url, self.model, self.timeout = url, model, timeout
        nomic = "nomic" in model
        self.doc_prefix = "search_document: " if nomic else ""
        self.query_prefix = "search_query: " if nomic else ""

    def _embed(self, inputs: List[str]) -> List[np.ndarray]:
        req = urllib.request.Request(
            f"{self.url}/api/embed",
            data=json.dumps({"model": self.model, "input": inputs,
                             "keep_alive": _keep_alive(get_settings().keep_alive)}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                data = json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            raise EmbeddingError(f"Ollama error {e.code}: {e.read().decode('utf-8', 'replace')[:200]}")
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise EmbeddingError(f"Cannot reach Ollama at {self.url}: {e}")
        embs = data.get("embeddings")
        if not embs or len(embs) != len(inputs):
            raise EmbeddingError("Unexpected response from Ollama /api/embed")
        return [_unit(np.asarray(e, dtype="float32")) for e in embs]

    def embed_documents(self, texts: List[str]) -> List[np.ndarray]:
        out: List[np.ndarray] = []
        for i in range(0, len(texts), 16):
            out += self._embed([self.doc_prefix + t for t in texts[i:i + 16]])
        return out

    def embed_query(self, text: str) -> np.ndarray:
        return self._embed([self.query_prefix + text])[0]


class FakeEmbedder:
    """Hashed bag-of-words. Similar wording -> similar vectors. For tests only."""
    dim = 1024      # wide enough that unrelated short texts rarely collide in tests

    def _vec(self, text: str) -> np.ndarray:
        v = np.zeros(self.dim, dtype="float32")
        for tok in re.findall(r"[a-z0-9]+", text.lower()):
            v[int(hashlib.md5(tok.encode()).hexdigest(), 16) % self.dim] += 1.0
        return _unit(v)

    def embed_documents(self, texts: List[str]) -> List[np.ndarray]:
        return [self._vec(t) for t in texts]

    def embed_query(self, text: str) -> np.ndarray:
        return self._vec(text)


@lru_cache
def get_embedder():
    s = get_settings()
    if s.embedder == "fake":
        return FakeEmbedder()
    return OllamaEmbedder(s.ollama_url, s.embed_model)


def ollama_status() -> dict:
    """For `python -m app.cli check-ollama`."""
    s = get_settings()
    try:
        with urllib.request.urlopen(f"{s.ollama_url}/api/tags", timeout=10) as r:
            names = [m["name"] for m in json.loads(r.read().decode("utf-8")).get("models", [])]
    except Exception as e:  # noqa: BLE001
        return {"reachable": False, "error": str(e)}
    def has(m): return any(n == m or n.startswith(m + ":") for n in names)
    return {"reachable": True, "models": names,
            "embed_model_present": has(s.embed_model), "chat_model_present": has(s.chat_model)}
