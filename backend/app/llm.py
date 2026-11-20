"""Chat-model backends. Production = Ollama /api/chat; tests = deterministic fake.

Model choice is configuration only (HRAG_CHAT_MODEL, HRAG_NUM_CTX), never code."""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from functools import lru_cache
from typing import Dict, List

from .config import get_settings


class LLMError(RuntimeError):
    pass


class OllamaChat:
    def __init__(self, url: str, model: str, num_ctx: int = 4096, timeout: int = 300):
        self.url, self.model, self.num_ctx, self.timeout = url, model, num_ctx, timeout

    def chat(self, messages: List[Dict[str, str]]) -> str:
        body = {"model": self.model, "messages": messages, "stream": False,
                "options": {"temperature": 0.1, "num_ctx": self.num_ctx}}
        req = urllib.request.Request(f"{self.url}/api/chat", data=json.dumps(body).encode("utf-8"),
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                data = json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            raise LLMError(f"Ollama error {e.code}: {e.read().decode('utf-8', 'replace')[:200]}")
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise LLMError(f"Cannot reach Ollama at {self.url}: {e}")
        text = (data.get("message") or {}).get("content")
        if not isinstance(text, str) or not text.strip():
            raise LLMError("Empty response from Ollama /api/chat")
        return text.strip()


class FakeLLM:
    """Deterministic: quotes the first source it is given. Records the last prompt for tests."""
    def __init__(self):
        self.last_messages: List[Dict[str, str]] = []

    def chat(self, messages: List[Dict[str, str]]) -> str:
        self.last_messages = messages
        user = messages[-1]["content"]
        m = re.search(r"<source id=\"1\"[^>]*>(.*?)</source>", user, re.S)
        if not m:
            return "I could not find that in the documents available to you."
        return f"According to the sources: {m.group(1).strip()[:200]} [1]"


@lru_cache
def get_llm():
    s = get_settings()
    if s.llm == "fake":
        return FakeLLM()
    return OllamaChat(s.ollama_url, s.chat_model, s.num_ctx, s.llm_timeout)
