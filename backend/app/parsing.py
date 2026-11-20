"""Turn uploaded files into plain text."""
from __future__ import annotations

import io
from pathlib import PurePath

TEXT_EXT = {".txt", ".md", ".csv", ".log"}
SUPPORTED = TEXT_EXT | {".pdf", ".docx"}


class UnsupportedFile(ValueError):
    pass


def extract_text(filename: str, data: bytes) -> str:
    ext = PurePath(filename).suffix.lower()
    if ext in TEXT_EXT:
        return data.decode("utf-8", errors="replace")
    if ext == ".pdf":
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(data))
        return "\n\n".join((p.extract_text() or "") for p in reader.pages)
    if ext == ".docx":
        import docx
        d = docx.Document(io.BytesIO(data))
        parts = [p.text for p in d.paragraphs]
        for t in d.tables:
            for row in t.rows:
                parts.append(" | ".join(c.text for c in row.cells))
        return "\n\n".join(parts)
    raise UnsupportedFile(f"Unsupported file type '{ext}'. Allowed: {', '.join(sorted(SUPPORTED))}")
