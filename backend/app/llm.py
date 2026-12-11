"""Chat-model backends. Production = Ollama /api/chat; tests = deterministic fake.

Model choice is configuration only (HRAG_CHAT_MODEL, HRAG_NUM_CTX, HRAG_KEEP_ALIVE, HRAG_MAX_TOKENS), never code."""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from functools import lru_cache
from typing import Dict, Iterator, List, Optional

from .config import get_settings


GPT_OSS_ROOM = 800      # extra tokens for gpt-oss's reasoning, so the answer is not cut off before it starts


class Cut(str):
    """An empty last piece of a stream: the model stopped because it reached the length limit, not because it was done."""


class LLMError(RuntimeError):
    pass


def _keep_alive(v: str):
    """Ollama wants a number (seconds, -1 = forever) or a duration string such as "60m"."""
    try:
        return int(v)
    except ValueError:
        return v


class OllamaChat:
    def __init__(self, url: str, model: str, num_ctx: int = 4096, timeout: int = 300,
                 keep_alive: str = "60m", max_tokens: int = 350, think: bool = False):
        self.url, self.model, self.num_ctx, self.timeout = url, model, num_ctx, timeout
        self.keep_alive, self.max_tokens = keep_alive, max_tokens
        # "thinking" models (qwen3.5, gemma4, ...) otherwise spend minutes reasoning before the first word
        self.think = think

    def _body(self, messages: List[Dict[str, str]], stream: bool, max_tokens=None) -> bytes:
        think, limit = self.think, max_tokens if max_tokens is not None else self.max_tokens
        if self.model.startswith("gpt-oss"):
            # it always reasons and takes a level, not true/false; the reasoning counts against the token cap
            think = "high" if self.think else "low"
            if limit > 1:                                    # not the one-token warm-up
                limit += GPT_OSS_ROOM
        return json.dumps({
            "model": self.model, "messages": messages, "stream": stream,
            "keep_alive": _keep_alive(self.keep_alive), "think": think,
            "options": {"temperature": 0, "num_ctx": self.num_ctx,        # facts from documents: no improvising
                        "num_predict": limit},
        }).encode("utf-8")

    def _open(self, body: bytes):
        req = urllib.request.Request(f"{self.url}/api/chat", data=body, headers={"Content-Type": "application/json"})
        try:
            return urllib.request.urlopen(req, timeout=self.timeout)
        except urllib.error.HTTPError as e:
            raise LLMError(f"Ollama error {e.code}: {e.read().decode('utf-8', 'replace')[:200]}")
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise LLMError(f"Cannot reach Ollama at {self.url}: {e}")

    def chat(self, messages: List[Dict[str, str]], max_tokens: Optional[int] = None) -> str:
        try:
            with self._open(self._body(messages, False, max_tokens)) as r:
                data = json.loads(r.read().decode("utf-8"))
        except (TimeoutError, OSError) as e:
            raise LLMError(f"Cannot reach Ollama at {self.url}: {e}")
        text = (data.get("message") or {}).get("content")
        if not isinstance(text, str) or not text.strip():
            raise LLMError("Empty response from Ollama /api/chat")
        return text.strip()

    def chat_stream(self, messages: List[Dict[str, str]], max_tokens: Optional[int] = None) -> Iterator[str]:
        """Yield the answer piece by piece as the model writes it."""
        got = False
        try:
            with self._open(self._body(messages, True, max_tokens)) as r:
                for line in r:
                    if not line.strip():
                        continue
                    d = json.loads(line.decode("utf-8"))
                    if d.get("error"):
                        raise LLMError(f"Ollama error: {str(d['error'])[:200]}")
                    piece = (d.get("message") or {}).get("content")
                    if piece:
                        got = True
                        yield piece
                    if d.get("done"):
                        if d.get("done_reason") == "length":
                            yield Cut()
                        break
        except (TimeoutError, OSError) as e:
            raise LLMError(f"Ollama stream interrupted: {e}")
        if not got:
            raise LLMError("Empty response from Ollama /api/chat")

    def warmup(self, system_prompt: str) -> None:
        """Load the model into memory so the first real question does not pay the load time."""
        msgs = [{"role": "system", "content": system_prompt}, {"role": "user", "content": "ok"}]
        with self._open(self._body(msgs, False, max_tokens=1)) as r:
            r.read()


class FakeLLM:
    """Deterministic: quotes the first source it is given. Records the last prompt for tests."""
    def __init__(self):
        self.last_messages: List[Dict[str, str]] = []
        self.last_max_tokens: Optional[int] = None

    def chat(self, messages: List[Dict[str, str]], max_tokens: Optional[int] = None) -> str:
        self.last_messages, self.last_max_tokens = messages, max_tokens
        user = messages[-1]["content"]
        m = re.search(r"<source id=\"1\"[^>]*>(.*?)</source>", user, re.S)
        if not m:
            return "I could not find that in the documents available to you."
        return f"According to the sources: {m.group(1).strip()[:200]} [1]"

    def chat_stream(self, messages: List[Dict[str, str]], max_tokens: Optional[int] = None) -> Iterator[str]:
        self.last_max_tokens = max_tokens
        for w in re.findall(r"\S+\s*", self.chat(messages, **({"max_tokens": max_tokens} if max_tokens else {}))):
            yield w

    def warmup(self, system_prompt: str) -> None:
        return None


@lru_cache
def get_llm():
    s = get_settings()
    if s.llm == "fake":
        return FakeLLM()
    return OllamaChat(s.ollama_url, s.chat_model, s.num_ctx, s.llm_timeout, s.keep_alive, s.max_tokens, s.think)
