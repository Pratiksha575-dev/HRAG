"""Render a document spec to a clean, professional A4 PDF (fpdf2, core fonts only, fully offline).

A spec is a dict:
  {"title", "subtitle", "kind", "classification", "code", "lab", "dept", "meta": [(key, value)...],
   "blocks": [("h", text) | ("p", text) | ("ul", [items]) | ("table", header, rows) | ("mark", "CONFIDENTIAL")...]}
Text must be Latin-1 after the small substitutions below (core PDF fonts)."""
from __future__ import annotations

from fpdf import FPDF

SUBST = {"–": "-", "—": "-", "‘": "'", "’": "'", "“": '"', "”": '"', "≥": ">=",
         "≤": "<=", "→": "->", "•": "-", "−": "-", "≈": "~", " ": " "}

LAB_COLORS = {  # (r, g, b) header accent per lab
    "Bengaluru Lab": (67, 56, 202),
    "Hyderabad Lab": (5, 150, 105),
    "Pune Lab": (217, 119, 6),
}
CLASS_COLORS = {"public": (22, 163, 74), "internal": (217, 119, 6), "confidential": (220, 38, 38)}


def clean(s: str) -> str:
    for a, b in SUBST.items():
        s = s.replace(a, b)
    try:
        s.encode("latin-1")
    except UnicodeEncodeError as e:
        raise ValueError(f"non Latin-1 character in text: {s[e.start:e.start + 20]!r}")
    return s


class Doc(FPDF):
    def __init__(self, spec: dict):
        super().__init__(format="A4")
        self.spec = spec
        self.accent = spec.get("accent") or LAB_COLORS.get(spec["lab"], (67, 56, 202))
        self.set_margins(20, 18, 20)
        self.set_auto_page_break(True, margin=20)
        self.set_title(clean(spec["title"]))
        self.set_author(spec.get("org_full", "Meridian Institute for Applied Research"))
        self.set_creator(f"{spec.get('org_short', 'MIAR')} document generator")

    def footer(self):
        s = self.spec
        self.set_y(-14)
        self.set_draw_color(*self.accent)
        self.set_line_width(0.3)
        self.line(20, self.get_y() - 1.5, 190, self.get_y() - 1.5)
        self.set_font("Helvetica", "", 7.5)
        self.set_text_color(110, 110, 120)
        level = s.get("badge", s["classification"]).title()
        left = clean(f"{s.get('org_short', 'MIAR')} | {s['lab']} | {s['dept']} | {s['code']} | {s['kind']} | {level}")
        self.cell(150, 5, left, align="L")
        self.cell(20, 5, f"Page {self.page_no()}/{{nb}}", align="R")


def render(spec: dict) -> bytes:
    pdf = Doc(spec)
    pdf.alias_nb_pages()
    pdf.add_page()
    r, g, b = pdf.accent

    # header band
    pdf.set_fill_color(r, g, b)
    pdf.rect(0, 0, 210, 14, "F")
    pdf.set_xy(20, 4)
    pdf.set_font("Helvetica", "B", 9)
    pdf.set_text_color(255, 255, 255)
    pdf.cell(130 if "org_name" in spec else 110, 6, clean(spec.get("org_name", "MERIDIAN INSTITUTE FOR APPLIED RESEARCH")))
    pdf.set_font("Helvetica", "", 9)
    pdf.cell(40 if "org_name" in spec else 60, 6, clean(spec.get("header_right", spec["lab"]).upper()), align="R")

    # title block
    pdf.set_xy(20, 24)
    pdf.set_text_color(30, 27, 75)
    pdf.set_font("Helvetica", "B", 19)
    pdf.multi_cell(170, 8.5, clean(spec["title"]), new_x="LMARGIN", new_y="NEXT")
    if spec.get("subtitle"):
        pdf.set_font("Helvetica", "", 11)
        pdf.set_text_color(90, 90, 110)
        pdf.ln(2.5)
        pdf.multi_cell(170, 6, clean(spec["subtitle"]), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)

    # classification badge
    cr, cg, cb = spec.get("badge_colour") or CLASS_COLORS[spec["classification"]]
    pdf.set_fill_color(cr, cg, cb)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 8)
    restricted = " - DEPARTMENT RESTRICTED" if "badge" in spec else " - DEPARTMENT ONLY"
    label = clean(spec.get("badge", spec["classification"].upper()) + (restricted if not spec.get("shareable", True) else ""))
    pdf.cell(pdf.get_string_width(label) + 8, 6, label, fill=True, align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)

    # metadata table
    pdf.set_text_color(40, 40, 60)
    pdf.set_font("Helvetica", "", 9.5)
    for k, v in spec["meta"]:
        pdf.multi_cell(170, 5.6, clean(f"**{k}:** {v}"), markdown=True, new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)
    pdf.set_draw_color(200, 200, 215)
    pdf.line(20, pdf.get_y(), 190, pdf.get_y())
    pdf.ln(5)

    for blk in spec["blocks"]:
        kind = blk[0]
        if kind == "h":
            pdf.ln(2)
            pdf.set_font("Helvetica", "B", 12.5)
            pdf.set_text_color(r, g, b)
            pdf.multi_cell(170, 7, clean(blk[1]), new_x="LMARGIN", new_y="NEXT")
            pdf.ln(3.5)
        elif kind == "p":
            pdf.set_font("Helvetica", "", 10.5)
            pdf.set_text_color(40, 40, 55)
            pdf.multi_cell(170, 5.6, clean(blk[1]), new_x="LMARGIN", new_y="NEXT")
            pdf.ln(2.5)
        elif kind == "ul":
            pdf.set_font("Helvetica", "", 10.5)
            pdf.set_text_color(40, 40, 55)
            for it in blk[1]:
                pdf.set_x(24)
                pdf.multi_cell(166, 5.6, "- " + clean(it), new_x="LMARGIN", new_y="NEXT")
            pdf.ln(2.5)
        elif kind == "table":
            header, rows = blk[1], blk[2]
            widths = blk[3] if len(blk) > 3 else None
            pdf.set_font("Helvetica", "", 9.5)
            pdf.set_text_color(40, 40, 55)
            pdf.set_fill_color(243, 244, 252)
            with pdf.table(col_widths=widths, text_align="LEFT", width=170, line_height=5.6,
                           headings_style=_heading_style(r, g, b),
                           cell_fill_color=(243, 244, 252), cell_fill_mode="ROWS") as table:
                hr = table.row()
                for h in header:
                    hr.cell(clean(str(h)))
                for row in rows:
                    rr = table.row()
                    for c in row:
                        rr.cell(clean(str(c)))
            pdf.ln(4)
        elif kind == "mark":
            # inline label markers, exactly as authors type them; they are stripped when the file is indexed
            pdf.set_font("Courier", "B", 8)
            pdf.set_text_color(150, 150, 165)
            pdf.cell(170, 4.5, clean(blk[1]), new_x="LMARGIN", new_y="NEXT")
            pdf.ln(1)
    return bytes(pdf.output())


def _heading_style(r, g, b):
    from fpdf.fonts import FontFace
    return FontFace(emphasis="BOLD", color=(255, 255, 255), fill_color=(r, g, b))
