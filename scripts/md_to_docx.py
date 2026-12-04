"""Convert a simple Markdown file (headings, paragraphs, bullets, numbered lists, tables, code blocks, bold, italic,
inline code) to a clean Word .docx. Used to produce docs/HRAG_Architecture_and_Access_Guide.docx from
docs/ARCHITECTURE.md.

    .venv\\Scripts\\python.exe scripts\\md_to_docx.py docs\\ARCHITECTURE.md docs\\HRAG_Architecture_and_Access_Guide.docx
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

ACCENT = RGBColor(0x43, 0x38, 0xCA)
INK = RGBColor(0x1E, 0x1B, 0x4B)
INLINE = re.compile(r"(\*\*[^*]+\*\*|`[^`]+`|\*[^*\s][^*]*\*)")


def shade(element, hex_fill: str):
    pr = element.get_or_add_tcPr() if hasattr(element, "get_or_add_tcPr") else element.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_fill)
    pr.append(shd)


def add_runs(par, text: str, size=None, color=None):
    for part in INLINE.split(text):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**"):
            r = par.add_run(part[2:-2])
            r.bold = True
        elif part.startswith("`") and part.endswith("`"):
            r = par.add_run(part[1:-1])
            r.font.name = "Consolas"
            r._element.rPr.rFonts.set(qn("w:eastAsia"), "Consolas")
            r.font.color.rgb = RGBColor(0x9D, 0x17, 0x4D)
            if size:
                r.font.size = Pt(size - 0.5)
            continue
        elif part.startswith("*") and part.endswith("*") and len(part) > 2:
            r = par.add_run(part[1:-1])
            r.italic = True
        else:
            r = par.add_run(part)
        if size:
            r.font.size = Pt(size)
        if color:
            r.font.color.rgb = color


def add_page_number(section):
    p = section.footer.paragraphs[0]
    p.alignment = 1
    r = p.add_run("HRAG  |  page ")
    r.font.size = Pt(8)
    r.font.color.rgb = RGBColor(0x64, 0x74, 0x8B)
    run = p.add_run()
    run.font.size = Pt(8)
    for tag, text in (("begin", None), (None, "PAGE"), ("end", None)):
        if tag:
            el = OxmlElement("w:fldChar")
            el.set(qn("w:fldCharType"), tag)
        else:
            el = OxmlElement("w:instrText")
            el.set(qn("xml:space"), "preserve")
            el.text = text
        run._r.append(el)


def split_row(line: str):
    cells = re.split(r"(?<!\\)\|", line.strip())
    if cells and cells[0].strip() == "":
        cells = cells[1:]
    if cells and cells[-1].strip() == "":
        cells = cells[:-1]
    return [c.strip().replace("\\|", "|") for c in cells]


def add_table(doc, rows):
    header, body = rows[0], rows[2:]            # rows[1] is the |---| separator
    n = len(header)
    t = doc.add_table(rows=1, cols=n)
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    for i, h in enumerate(header):
        c = t.rows[0].cells[i]
        c.text = ""
        add_runs(c.paragraphs[0], h, size=9, color=RGBColor(255, 255, 255))
        for r in c.paragraphs[0].runs:
            r.bold = True
        shade(c._tc, "4338CA")
    for ri, row in enumerate(body):
        cells = t.add_row().cells
        for i in range(n):
            txt = row[i] if i < len(row) else ""
            cells[i].text = ""
            add_runs(cells[i].paragraphs[0], txt, size=9)
            if ri % 2:
                shade(cells[i]._tc, "F3F4FC")
    for row in t.rows:
        for c in row.cells:
            for p in c.paragraphs:
                p.paragraph_format.space_after = Pt(1)
                p.paragraph_format.space_before = Pt(1)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


def convert(src: Path, dst: Path):
    lines = src.read_text(encoding="utf-8").splitlines()
    lines = [re.sub(r"\[([^\[\]]+)\]\([^)\s]+\)", r"\1", line) for line in lines]   # links: keep the words
    doc = Document()
    sec = doc.sections[0]
    sec.left_margin = sec.right_margin = Cm(2)
    sec.top_margin = sec.bottom_margin = Cm(2)
    st = doc.styles["Normal"]
    st.font.name = "Calibri"
    st.font.size = Pt(10.5)
    st.paragraph_format.space_after = Pt(6)
    for name, size in (("Heading 1", 17), ("Heading 2", 13.5), ("Heading 3", 11.5)):
        h = doc.styles[name]
        h.font.name = "Calibri"
        h.font.size = Pt(size)
        h.font.bold = True
        h.font.color.rgb = ACCENT if name != "Heading 3" else INK
        h.paragraph_format.space_before = Pt(14 if name == "Heading 1" else 10)
        h.paragraph_format.space_after = Pt(4)
    add_page_number(sec)

    i, first_h1 = 0, True
    while i < len(lines):
        line = lines[i]
        s = line.rstrip()
        if s.startswith("```"):
            i += 1
            block = []
            while i < len(lines) and not lines[i].startswith("```"):
                block.append(lines[i].rstrip("\n"))
                i += 1
            for b in block:
                p = doc.add_paragraph()
                p.paragraph_format.space_after = Pt(0)
                p.paragraph_format.left_indent = Cm(0.3)
                r = p.add_run(b if b else " ")
                r.font.name = "Consolas"
                r._element.rPr.rFonts.set(qn("w:eastAsia"), "Consolas")
                r.font.size = Pt(7.5)
                shade(p._p, "F1F5F9")
            doc.add_paragraph().paragraph_format.space_after = Pt(2)
            i += 1
            continue
        if re.match(r"^\s*\|", s):
            rows = []
            while i < len(lines) and re.match(r"^\s*\|", lines[i]):
                rows.append(split_row(lines[i]))
                i += 1
            if len(rows) >= 2:
                add_table(doc, rows)
            continue
        m = re.match(r"^(#{1,3})\s+(.*)", s)
        if m:
            level, text = len(m.group(1)), m.group(2)
            if level == 1 and first_h1:
                p = doc.add_paragraph()
                r = p.add_run(text)
                r.bold = True
                r.font.size = Pt(24)
                r.font.color.rgb = INK
                first_h1 = False
            else:
                doc.add_heading(re.sub(r"[`*]", "", text), level=min(level, 3) if level > 1 else 1)
            i += 1
            continue
        if s.strip() == "---":
            i += 1
            continue
        if s.strip() == "":
            i += 1
            continue
        bm = re.match(r"^(\s*)[-*]\s+(.*)", s)
        if bm:
            indent = len(bm.group(1)) // 3
            p = doc.add_paragraph(style="List Bullet" if indent == 0 else "List Bullet 2")
            add_runs(p, bm.group(2))
            p.paragraph_format.space_after = Pt(2)
            i += 1
            continue
        nm = re.match(r"^(\s*)(\d+)\.\s+(.*)", s)
        if nm:
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Cm(0.9 + 0.6 * (len(nm.group(1)) // 3))
            p.paragraph_format.first_line_indent = Cm(-0.6)
            p.paragraph_format.space_after = Pt(3)
            add_runs(p, f"{nm.group(2)}.  {nm.group(3)}")
            i += 1
            continue
        if s.startswith(">"):
            text = s.lstrip("> ").strip()
            j = i + 1
            while j < len(lines) and lines[j].startswith(">"):
                text += " " + lines[j].lstrip("> ").strip()
                j += 1
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Cm(0.8)
            shade(p._p, "EEF2FF")
            add_runs(p, text)
            i = j
            continue
        # paragraph: join following plain lines
        text = s.strip()
        j = i + 1
        while j < len(lines) and lines[j].strip() and not re.match(r"^\s*([-*]\s|\d+\.\s|\||#|```|>|---)", lines[j]):
            text += " " + lines[j].strip()
            j += 1
        p = doc.add_paragraph()
        add_runs(p, text)
        i = j
    dst.parent.mkdir(parents=True, exist_ok=True)
    doc.save(dst)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("usage: md_to_docx.py input.md output.docx")
    convert(Path(sys.argv[1]), Path(sys.argv[2]))
    print("written", sys.argv[2])
