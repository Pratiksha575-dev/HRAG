"""Settings from environment variables (optionally a .env file in the project root)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _load_dotenv() -> None:
    f = ROOT / ".env"
    if not f.exists():
        return
    for line in f.read_text(encoding="utf-8-sig").splitlines():        # -sig: Notepad / PowerShell add a BOM
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())


@dataclass(frozen=True)
class Settings:
    database_url: str
    jwt_secret: str
    jwt_ttl_minutes: int
    migrations_dir: Path
    public_org_wide: bool
    cors_origins: list
    ollama_url: str
    embed_model: str
    chat_model: str
    embedder: str          # "ollama" | "fake" (tests)
    max_upload_mb: int
    chunk_chars: int
    llm: str               # "ollama" | "fake" (tests)
    num_ctx: int           # LLM context window passed to Ollama
    llm_timeout: int
    top_k: int             # chunks put into the prompt
    min_similarity: float  # cosine gate for "relevant"
    history_turns: int     # earlier user questions of the SAME session given to the model
    keep_alive: str        # how long Ollama keeps the models loaded after a request ("30m", "-1" = forever)
    max_tokens: int        # cap on generated tokens (bounds answer time)
    warmup: bool           # load models into memory when the API starts
    general_knowledge: bool   # may plainly general questions be answered from the model alone, clearly marked
    detail_tokens: int     # cap on generated tokens when a detailed explanation is asked for
    vision_model: str      # Ollama vision model that describes pictures inside documents; empty = pictures are skipped
    vision_max_pictures: int   # most pictures read from one file (each takes a model call)
    vision_timeout: int    # seconds allowed for one picture
    vision_min_bytes: int  # smaller images (logos, icons) are not read
    think: bool            # let a "thinking" model reason before answering (much slower)


@lru_cache
def get_settings() -> Settings:
    _load_dotenv()
    secret = os.environ.get("HRAG_JWT_SECRET")
    if not secret:
        if os.environ.get("HRAG_ENV", "dev") == "dev":
            secret = "dev-only-secret-change-me-dev-only-secret"
        else:
            raise RuntimeError("HRAG_JWT_SECRET must be set when HRAG_ENV != dev")
    return Settings(
        database_url=os.environ.get(
            "HRAG_DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/hrag"
        ),
        jwt_secret=secret,
        jwt_ttl_minutes=int(os.environ.get("HRAG_JWT_TTL_MINUTES", "480")),
        migrations_dir=Path(os.environ.get("HRAG_MIGRATIONS_DIR", ROOT / "db")),
        public_org_wide=os.environ.get("HRAG_PUBLIC_ORG_WIDE", "true").lower() == "true",
        cors_origins=os.environ.get("HRAG_CORS_ORIGINS", "*").split(","),
        ollama_url=os.environ.get("HRAG_OLLAMA_URL", "http://localhost:11434").rstrip("/"),
        embed_model=os.environ.get("HRAG_EMBED_MODEL", "nomic-embed-text"),
        chat_model=os.environ.get("HRAG_CHAT_MODEL", "llama3.1:8b"),
        embedder=os.environ.get("HRAG_EMBEDDER", "ollama"),
        max_upload_mb=int(os.environ.get("HRAG_MAX_UPLOAD_MB", "25")),
        chunk_chars=int(os.environ.get("HRAG_CHUNK_CHARS", "900")),
        llm=os.environ.get("HRAG_LLM", "ollama"),
        num_ctx=int(os.environ.get("HRAG_NUM_CTX", "4096")),
        llm_timeout=int(os.environ.get("HRAG_LLM_TIMEOUT", "300")),
        top_k=int(os.environ.get("HRAG_TOP_K", "4")),
        min_similarity=float(os.environ.get("HRAG_MIN_SIMILARITY", "0.55")),
        history_turns=int(os.environ.get("HRAG_HISTORY_TURNS", "3")),
        keep_alive=os.environ.get("HRAG_KEEP_ALIVE", "60m"),
        max_tokens=int(os.environ.get("HRAG_MAX_TOKENS", "300")),
        warmup=os.environ.get("HRAG_WARMUP", "true").lower() == "true",
        general_knowledge=os.environ.get("HRAG_GENERAL_KNOWLEDGE", "false").lower() == "true",
        detail_tokens=int(os.environ.get("HRAG_DETAIL_TOKENS", "700")),
        vision_model=os.environ.get("HRAG_VISION_MODEL", "llava:7b").strip(),
        vision_max_pictures=int(os.environ.get("HRAG_VISION_MAX_PICTURES", "6")),
        vision_timeout=int(os.environ.get("HRAG_VISION_TIMEOUT", "180")),
        vision_min_bytes=int(os.environ.get("HRAG_VISION_MIN_BYTES", "8000")),
        think=os.environ.get("HRAG_THINK", "false").lower() == "true",
    )
