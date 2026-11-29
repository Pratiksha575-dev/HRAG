"""Build docs/HRAG_Overview.pdf: the short overview (at most 3 pages) with ONE picture.

    .venv\\Scripts\\python.exe scripts\\make_overview_pdf.py
Uses fpdf2 (core fonts, so text is Latin-1) and the picture from scripts/make_overview_image.py."""
from __future__ import annotations

import re
from pathlib import Path

from fpdf import FPDF
from fpdf.fonts import FontFace

ROOT = Path(__file__).resolve().parents[1]
IMG = ROOT / "docs" / "images" / "hrag_overview.png"
OUT = ROOT / "docs" / "HRAG_Overview.pdf"
ACCENT, INK, MUTED = (67, 56, 202), (30, 27, 75), (100, 116, 139)
ITALIC = re.compile(r"(?<!\*)\*([^*\s][^*]*)\*(?!\*)")
L = 18                      # left/right margin (mm)
W = 210 - 2 * L


class Doc(FPDF):
    def footer(self):
        self.set_y(-10)
        self.set_font("Helvetica", "", 8)
        self.set_text_color(*MUTED)
        self.cell(0, 5, f"HRAG overview  |  page {self.page_no()}/{{nb}}", align="C")


pdf = Doc(format="A4")
pdf.alias_nb_pages()
pdf.set_margins(L, 14, L)
pdf.set_auto_page_break(True, margin=14)
pdf.add_page()


def clean(s: str) -> str:
    s = ITALIC.sub(r"__\1__", s)          # *italic* -> fpdf2 markdown italics
    return (s.replace("`", "").replace("•", "-").replace("—", "-").replace("–", "-")
             .replace("‘", "'").replace("’", "'"))


def heading(text):
    if pdf.will_page_break(34):          # never leave a heading alone at the bottom of a page
        pdf.add_page()
    pdf.ln(2.5)
    pdf.set_font("Helvetica", "B", 12.5)
    pdf.set_text_color(*ACCENT)
    pdf.cell(0, 6.5, clean(text), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(0.8)


def para(text, size=9.6, after=1.8):
    pdf.set_font("Helvetica", "", size)
    pdf.set_text_color(40, 40, 55)
    pdf.multi_cell(0, 4.5, clean(text), markdown=True, new_x="LMARGIN", new_y="NEXT")
    pdf.ln(after)


def bullet(text, size=9.6):
    pdf.set_font("Helvetica", "", size)
    pdf.set_text_color(40, 40, 55)
    y = pdf.get_y()
    pdf.set_x(L + 2)
    pdf.cell(4, 4.5, "-")
    pdf.set_xy(L + 6, y)
    pdf.multi_cell(W - 6, 4.5, clean(text), markdown=True, new_x="LMARGIN", new_y="NEXT")
    pdf.ln(0.9)


def table(header, rows, widths):
    pdf.set_font("Helvetica", "", 8.8)
    pdf.set_text_color(40, 40, 55)
    pdf.set_fill_color(243, 244, 252)
    with pdf.table(col_widths=widths, width=W, text_align="LEFT", line_height=4.3,
                   headings_style=FontFace(emphasis="BOLD", color=(255, 255, 255), fill_color=ACCENT),
                   cell_fill_color=(243, 244, 252), cell_fill_mode="ROWS") as t:
        r = t.row()
        for h in header:
            r.cell(clean(h))
        for row in rows:
            r = t.row()
            for c in row:
                r.cell(clean(c))
    pdf.ln(2)


# ------------------------------------------------------------------ title and the one picture
pdf.set_font("Helvetica", "B", 22)
pdf.set_text_color(*INK)
pdf.cell(0, 10, "HRAG at a glance", new_x="LMARGIN", new_y="NEXT")
pdf.set_font("Helvetica", "", 10.5)
pdf.set_text_color(*MUTED)
pdf.cell(0, 6, "A hierarchical, access-controlled chatbot for your own documents. Fully offline.", new_x="LMARGIN", new_y="NEXT")
pdf.ln(2.5)
pdf.image(str(IMG), x=L, y=pdf.get_y(), w=W)
pdf.set_y(pdf.get_y() + W * 0.75 + 1.5)

# ------------------------------------------------------------------ text
heading("What it is")
para("HRAG lets an organisation ask questions of its own documents, answered by an AI, while guaranteeing that each person "
     "only ever receives answers built from content their role allows. It follows the structure **HQ, labs (branches), "
     "departments, projects**, and every department keeps its own private store. Everything runs offline on one server PC "
     "(PostgreSQL, Ollama for the AI models, and a FastAPI backend); people use a desktop app over the local network. The "
     "app holds no data and no permission logic.")

heading("How it works")
bullet("**Upload.** A file is permission-checked, read (PDF, Word or text, keeping paragraphs and tables), split into passages "
       "that **never mix privacy labels**, turned into vectors by a local embedding model, and stored in the owning "
       "department's private database schema. Authors label whole files or single paragraphs, for example "
       "[[CONFIDENTIAL]] ... [[/CONFIDENTIAL]].")
bullet("**Ask.** For every question the server works out what the user may read (role, department, clearance and the grants "
       "active right now), searches **only** those passages, re-checks each one with the permission engine, and gives the AI "
       "only readable text. It then verifies the answer (figures, ids and links must appear in the sources) and saves the "
       "chat and an audit entry. Earlier answers are never reused as context, so revoked content cannot reappear.")
bullet("**Replies.** *Answered* with clickable sources; *answered plus a restricted notice* when hidden content matches "
       "better; *RESTRICTED* with a Request access button (only the owning department's name is revealed); or *no match*.")

heading("Users and access")
table(["Role", "Can read", "Can also do"],
      [["Employee", "Own department up to internal; all public content; content granted to the department",
        "Chat, upload (never confidential), request access"],
       ["Department head (HOD)", "Everything in the department, including dept-only",
        "Approve requests, create and revoke grants, manage employees and clearance, projects, department audit"],
       ["Lab director", "Everything in every department of the lab",
        "All of the above for the lab; add departments and people; lab audit"],
       ["HQ", "Everything, everywhere", "Create labs, departments and HQ users; full audit log"]],
      (30, 62, 82))
para("Management has no secrets from the chain above it, but authority stops at the border: a director does not see another "
     "lab's confidential content, and an HOD does not see another department's, unless a grant or an approved request gives "
     "it. An admin can raise one employee to *confidential* inside their own department only.")

heading("Privacy levels")
table(["Level", "Who can read it"],
      [["Public", "Everyone in the organisation (the public tier; can be limited to the owning department)"],
       ["Internal", "The owning department and its management chain"],
       ["Confidential", "Department head, lab director and HQ; employees only with a raised clearance"],
       ["Dept-only (a flag)", "Only the owning department and its management chain; NEVER exposed through a grant or the public tier"]],
      (34, 140))

heading("Grants and access requests")
bullet("A **grant** lets an owning department share content with another department or a whole lab. It can be limited to one "
       "**project**, capped at a **maximum level**, given an **expiry**, and **revoked** at any time.")
bullet("A grant only exposes shareable content: never dept-only, never above its level, and it never changes a user's access to "
       "their own department. Grants are re-read on every request, so **revocation and expiry apply on the next question**. "
       "They are created by the owner's department head, its lab director, or HQ.")
bullet("An **access request** starts from a restricted reply. The owner approves (choosing level, project, expiry) and a grant "
       "is created, or, for a request from the same department, the employee's clearance is raised.")
bullet("*Example:* Pune Battery Materials grants Bengaluru AI & Machine Learning its NaStore project at internal level. "
       "Bengaluru staff can read NaStore's report, but not its confidential cost paragraph and not other Pune projects.")

heading("Main features")
feat = [["Chat with clickable sources and streamed answers", "Source viewer that blurs paragraphs you may not read"],
        ["Upload with a paragraph-labelling helper", "Restricted replies with one-click access requests"],
        ["Grants with project, level and expiry", "Organisation, user, clearance and project admin"],
        ["Audit log of every action (never document text)", "Light and dark themes; Windows installer"]]
pdf.set_font("Helvetica", "", 9.4)
pdf.set_text_color(40, 40, 55)
for a, b in feat:
    y = pdf.get_y()
    pdf.set_x(L + 2)
    pdf.cell(W / 2 - 2, 5, "-  " + clean(a))
    pdf.cell(W / 2, 5, "-  " + clean(b), new_x="LMARGIN", new_y="NEXT")

heading("Running it, and the demo")
para("**Needs:** Windows 10/11, Python 3.12, PostgreSQL 16 and Ollama with nomic-embed-text and a chat model (llama3.2 on a "
     "CPU-only PC). **Start:** start_backend.bat, then the desktop app with the server address http://localhost:8000. "
     "**No internet:** build an offline bundle with scripts\\make_offline_bundle.ps1 and run setup_offline.ps1 on the other PC.")
para("**Demo data:** a fictional research institute with 3 labs (Bengaluru, Hyderabad, Pune), 9 departments, 18 projects and 44 "
     "PDFs at different privacy levels. Sign in as ananya.krishnan (employee), rohan.mehta (department head), meera.iyer "
     "(lab director) or anjali.rao (HQ) with the password chosen when loading the demo. Ask the grid-forecasting licence fee "
     "as the employee (RESTRICTED) and as the head (answered). **More:** README.md, docs/ARCHITECTURE.md, docs/DEMO.md.", after=0)

pdf.output(str(OUT))
print("written", OUT, "pages:", pdf.page_no())
