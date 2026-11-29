"""Build docs/HRAG_Overview.docx: a short (3 pages at most) overview with ONE picture.

    .venv\\Scripts\\python.exe scripts\\make_overview_doc.py
The picture comes from scripts/make_overview_image.py (docs/images/hrag_overview.png)."""
from __future__ import annotations

import sys
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Cm, Pt, RGBColor

sys.path.insert(0, str(Path(__file__).resolve().parent))
from md_to_docx import ACCENT, INK, add_page_number, add_runs, shade   # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
IMG = ROOT / "docs" / "images" / "hrag_overview.png"
OUT = ROOT / "docs" / "HRAG_Overview.docx"

doc = Document()
sec = doc.sections[0]
sec.page_width, sec.page_height = Cm(21), Cm(29.7)
sec.left_margin = sec.right_margin = Cm(1.8)
sec.top_margin, sec.bottom_margin = Cm(1.5), Cm(1.5)
normal = doc.styles["Normal"]
normal.font.name = "Calibri"
normal.font.size = Pt(10)
normal.paragraph_format.space_after = Pt(3)
normal.paragraph_format.line_spacing = 1.05
add_page_number(sec)


def heading(text):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(8)
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.keep_with_next = True
    r = p.add_run(text)
    r.bold = True
    r.font.size = Pt(12.5)
    r.font.color.rgb = ACCENT
    return p


def para(text, after=3):
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(after)
    add_runs(p, text)
    return p


def bullet(text):
    p = doc.add_paragraph(style="List Bullet")
    p.paragraph_format.space_after = Pt(1.5)
    add_runs(p, text)
    return p


def table(header, rows, widths):
    t = doc.add_table(rows=1, cols=len(header))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    for i, h in enumerate(header):
        c = t.rows[0].cells[i]
        c.width = Cm(widths[i])
        c.text = ""
        add_runs(c.paragraphs[0], h, size=9, color=RGBColor(255, 255, 255))
        for r in c.paragraphs[0].runs:
            r.bold = True
        shade(c._tc, "4338CA")
    for ri, row in enumerate(rows):
        cells = t.add_row().cells
        for i, txt in enumerate(row):
            cells[i].width = Cm(widths[i])
            cells[i].text = ""
            add_runs(cells[i].paragraphs[0], txt, size=9)
            if ri % 2:
                shade(cells[i]._tc, "F3F4FC")
    for row in t.rows:
        for c in row.cells:
            for p in c.paragraphs:
                p.paragraph_format.space_after = Pt(1)
                p.paragraph_format.space_before = Pt(1)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)


# ------------------------------------------------------------------ title + the one picture
p = doc.add_paragraph()
p.paragraph_format.space_after = Pt(0)
r = p.add_run("HRAG at a glance")
r.bold = True
r.font.size = Pt(22)
r.font.color.rgb = INK
p = doc.add_paragraph()
r = p.add_run("A hierarchical, access-controlled chatbot for your own documents. Fully offline.")
r.font.size = Pt(11)
r.font.color.rgb = RGBColor(0x64, 0x74, 0x8B)
p.paragraph_format.space_after = Pt(4)

pic = doc.add_paragraph()
pic.alignment = WD_ALIGN_PARAGRAPH.CENTER
pic.paragraph_format.space_after = Pt(2)
pic.add_run().add_picture(str(IMG), width=Cm(17.2))

# ------------------------------------------------------------------ what it is + workflow
heading("What it is")
para("HRAG lets an organisation ask questions of its own documents, answered by an AI, while guaranteeing that each "
     "person only ever receives answers built from content their role allows. It follows the structure **HQ, labs "
     "(branches), departments, projects**, and every department keeps its own private store. Everything runs offline "
     "on one server PC (PostgreSQL, Ollama for the AI models, and a FastAPI backend); people use a desktop app over the "
     "local network. The app holds no data and no permission logic.")

heading("How it works")
bullet("**Upload.** A file is permission-checked, read (PDF, Word or text, keeping paragraphs and tables), split into "
       "passages that **never mix privacy labels**, turned into vectors by a local embedding model, and stored in the "
       "owning department's private database schema. Authors label whole files or single paragraphs, for example "
       "`[[CONFIDENTIAL]] ... [[/CONFIDENTIAL]]`.")
bullet("**Ask.** For every question the server works out what the user may read (role, department, clearance and the "
       "grants active right now), searches **only** those passages, re-checks each one with the permission engine, "
       "and gives the AI only readable text. It then verifies the answer (figures, ids and links must appear in the "
       "sources) and saves the chat and an audit entry. Earlier answers are never reused as context, so revoked "
       "content cannot reappear.")
bullet("**Replies.** *Answered* with clickable sources; *answered plus a restricted notice* when hidden content "
       "matches better; *RESTRICTED* with a Request access button (only the owning department's name is revealed); or "
       "*no match*.")

# ------------------------------------------------------------------ roles and privacy
heading("Users and access")
table(["Role", "Can read", "Can also do"],
      [["Employee", "Own department up to internal; all public content; content granted to the department",
        "Chat, upload (never confidential), request access"],
       ["Department head (HOD)", "Everything in the department, including dept-only",
        "Approve requests, create and revoke grants, manage employees and clearance, projects, department audit"],
       ["Lab director", "Everything in every department of the lab",
        "All of the above for the lab; add departments and people; lab audit"],
       ["HQ", "Everything, everywhere", "Create labs, departments and HQ users; full audit log"]],
      [3.4, 6.6, 7.2])
para("Management has no secrets from the chain above it, but authority stops at the border: a director does not see "
     "another lab's confidential content, and an HOD does not see another department's, unless a grant or an approved "
     "request gives it. An admin can raise one employee to *confidential* inside their own department only.", 2)

heading("Privacy levels")
table(["Level", "Who can read it"],
      [["Public", "Everyone in the organisation (the public tier; can be limited to the owning department)"],
       ["Internal", "The owning department and its management chain"],
       ["Confidential", "Department head, lab director and HQ; employees only with a raised clearance"],
       ["Dept-only (a flag)", "Only the owning department and its management chain; **never** exposed through a grant "
                              "or the public tier"]],
      [3.4, 13.8])

# ------------------------------------------------------------------ grants
heading("Grants and access requests")
bullet("A **grant** lets an owning department share content with another department or a whole lab. It can be limited "
       "to one **project**, capped at a **maximum level**, given an **expiry**, and **revoked** at any time.")
bullet("A grant only exposes shareable content, never dept-only, never above its level, and never changes a user's "
       "access to their own department. Grants are re-read on every request, so **revocation and expiry apply on the "
       "next question**. They are created by the owner's department head, its lab director, or HQ.")
bullet("An **access request** starts from a restricted reply. The owner approves (choosing level, project, expiry) and a "
       "grant is created, or, for a request from the same department, the employee's clearance is raised.")
bullet("*Example:* Pune Battery Materials grants Bengaluru AI & Machine Learning its NaStore project at internal level. "
       "Bengaluru staff can read NaStore's report, but not its confidential cost paragraph and not other Pune projects.")

# ------------------------------------------------------------------ features + run
heading("Main features")
feat = [("Chat with clickable sources and streamed answers", "Source viewer that blurs paragraphs you may not read"),
        ("Upload with a paragraph-labelling helper", "Restricted replies with one-click access requests"),
        ("Grants with project, level and expiry", "Organisation, user, clearance and project admin"),
        ("Audit log of every action (never document text)", "Light and dark themes; Windows installer")]
t = doc.add_table(rows=0, cols=2)
t.autofit = False
for a, b in feat:
    cells = t.add_row().cells
    for c, txt in zip(cells, (a, b)):
        c.width = Cm(8.6)
        c.text = ""
        add_runs(c.paragraphs[0], "•  " + txt, size=9.5)
        c.paragraphs[0].paragraph_format.space_after = Pt(1)
doc.add_paragraph().paragraph_format.space_after = Pt(0)

heading("Running it, and the demo")
para("**Needs:** Windows 10/11, Python 3.12, PostgreSQL 16 and Ollama with `nomic-embed-text` and a chat model "
     "(`llama3.2` on a CPU-only PC). **Start:** `start_backend.bat`, then the desktop app with the server address "
     "`http://localhost:8000`. **No internet:** build an offline bundle with `scripts\\make_offline_bundle.ps1` and run "
     "`setup_offline.ps1` on the other PC.", 3)
para("**Demo data:** a fictional research institute with 3 labs (Bengaluru, Hyderabad, Pune), 9 departments, 18 projects "
     "and 44 PDFs at different privacy levels. Sign in as `ananya.krishnan` (employee), `rohan.mehta` (department head), "
     "`meera.iyer` (lab director) or `anjali.rao` (HQ) with the password chosen when loading the demo. Ask the "
     "grid-forecasting licence fee as the employee (RESTRICTED) and as the head (answered). "
     "**More:** README.md, docs/ARCHITECTURE.md, docs/DEMO.md.", 0)

doc.save(OUT)
print("written", OUT)
