"""Pictures inside documents (a chart pasted as an image, a diagram, a photographed table), described in words by a local
vision model so they can be searched and asked about like any other passage.

Nothing leaves the machine: the model is one Ollama runs (HRAG_VISION_MODEL, "llava:7b" by default; empty switches
this off). A description is text like any other: it is labelled with the passage around it, checked by the same guard
and marked as automatic, since a small model can misread a value. A picture it cannot describe, or any trouble with the
model, only means that picture is left out."""
from __future__ import annotations

import base64
import json
import urllib.error
import urllib.request
from functools import lru_cache
from typing import Optional

from .config import get_settings

PROMPT = ("Describe this picture so that someone searching a document archive can find it. If it is a chart or graph, "
          "give its title, the axes, each series and the values you can actually read. If it is a diagram or flow "
          "chart, list the boxes and how they connect. If it is a table, write its rows. Copy visible text exactly. "
          "Do not guess: leave out anything you cannot read.")


def enabled() -> bool:
    s = get_settings()
    return bool(s.vision_model) and s.llm != "fake" and s.vision_max_pictures > 0


@lru_cache(maxsize=4)
def _installed(url: str, model: str) -> bool:
    """Whether Ollama has the model. Asked once per run: a missing model is not retried for every picture."""
    try:
        with urllib.request.urlopen(f"{url}/api/tags", timeout=5) as r:
            names = {m.get("name", "") for m in json.loads(r.read().decode("utf-8")).get("models", [])}
    except (urllib.error.URLError, OSError, ValueError):
        return False
    return model in names or f"{model}:latest" in names


def describe(data: bytes) -> Optional[str]:
    """Words for one picture, or None when it cannot be done (model missing, too slow, nothing to say)."""
    s = get_settings()
    if not enabled() or not _installed(s.ollama_url, s.vision_model):
        return None
    body = json.dumps({
        "model": s.vision_model, "stream": False, "keep_alive": s.keep_alive if not s.keep_alive.lstrip("-").isdigit()
        else int(s.keep_alive),
        "messages": [{"role": "user", "content": PROMPT, "images": [base64.b64encode(data).decode("ascii")]}],
        "options": {"temperature": 0, "num_predict": 450},
    }).encode("utf-8")
    req = urllib.request.Request(f"{s.ollama_url}/api/chat", data=body, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=s.vision_timeout) as r:
            text = ((json.loads(r.read().decode("utf-8")).get("message") or {}).get("content") or "").strip()
    except (urllib.error.URLError, OSError, ValueError):
        return None
    return " ".join(text.split()) or None


def get_limit() -> int:
    return get_settings().vision_max_pictures


def worth_reading(data: bytes) -> bool:
    """Small images are logos, bullets and icons: not worth minutes of a model's time."""
    return len(data) >= get_settings().vision_min_bytes
