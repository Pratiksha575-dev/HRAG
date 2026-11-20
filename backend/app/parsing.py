"""Turn uploaded files into plain text."""
from __future__ import annotations

import io
import re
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
        return "\n\n".join(_pdf_page_text(p) for p in reader.pages)
    if ext == ".docx":
        import docx
        d = docx.Document(io.BytesIO(data))
        parts = [p.text for p in d.paragraphs]
        for t in d.tables:
            for row in t.rows:
                parts.append(" | ".join(c.text for c in row.cells))
        return "\n\n".join(parts)
    raise UnsupportedFile(f"Unsupported file type '{ext}'. Allowed: {', '.join(sorted(SUPPORTED))}")


_PAGE_FOOTER = re.compile(r".*\bPage\s+\d+\s*(/|of)\s*\d+\s*$", re.I)
_CELL_GAP = re.compile(r"\s{3,}")


def _pdf_page_text(page) -> str:
    """Layout-aware text of one PDF page: paragraph breaks and table rows survive, wrapped lines are re-joined,
    running page-number footers are dropped. Falls back to plain extraction if layout mode fails."""
    try:
        raw = page.extract_text(extraction_mode="layout") or ""
    except Exception:
        raw = page.extract_text() or ""
    lines = [l.rstrip() for l in raw.split("\n")]
    while lines and not lines[-1].strip():
        lines.pop()
    if lines and _PAGE_FOOTER.match(lines[-1].strip()):
        lines.pop()
    # table cells are separated by runs of spaces -> " | "; ordinary lines keep their single spaces
    lines = [_CELL_GAP.sub(" | ", l.strip()) if l.strip() else "" for l in lines]
    blocks, cur = [], []
    for l in lines + [""]:
        if l:
            cur.append(l)
        elif cur:
            blocks.append(cur)
            cur = []
    out = []
    for b in blocks:
        structured = any(" | " in l or l.startswith("- ") for l in b)
        out.append("\n".join(b) if structured else " ".join(b))
    return "\n\n".join(out)
