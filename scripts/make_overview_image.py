"""Draw the one-picture overview of HRAG (roles, ask flow, upload flow, privacy levels, sharing, storage).

    .venv\\Scripts\\python.exe scripts\\make_overview_image.py [out.png]

Pure Pillow, offline. Drawn at 2x and downsampled for smooth edges. Output: docs/images/hrag_overview.png (2000 x 1500)."""
from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

S = 2
W, H = 2000, 1500
FONT, BOLD = r"C:\Windows\Fonts\segoeui.ttf", r"C:\Windows\Fonts\segoeuib.ttf"

INK, MUTED = "#1E1B4B", "#475569"
INDIGO, VIOLET, SKY = "#4338CA", "#7C3AED", "#0284C7"
GREEN, AMBER, ROSE, SLATE = "#059669", "#D97706", "#E11D48", "#334155"

img = Image.new("RGB", (W * S, H * S), "#EEF0FF")
d = ImageDraw.Draw(img)


def f(size, bold=False):
    return ImageFont.truetype(BOLD if bold else FONT, int(size * S))


def rr(x, y, w, h, fill="#FFFFFF", outline="#C7D2FE", r=20, width=3):
    d.rounded_rectangle([x * S, y * S, (x + w) * S, (y + h) * S], radius=r * S, fill=fill, outline=outline, width=width * S)


def wrap(s, font, maxw):
    lines, cur = [], ""
    for word in s.split():
        t = (cur + " " + word).strip()
        if font.getlength(t) <= maxw * S or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def text(x, y, s, size, color=INK, bold=False, anchor="la"):
    d.text((x * S, y * S), s, font=f(size, bold), fill=color, anchor=anchor)


def para(x, y, w, s, size, color=MUTED, bold=False, lh=1.22):
    font = f(size, bold)
    for ln in wrap(s, font, w):
        d.text((x * S, y * S), ln, font=font, fill=color)
        y += size * lh
    return y


def arrow(x1, y1, x2, y2, color=INDIGO, w=7, head=22):
    d.line([x1 * S, y1 * S, x2 * S, y2 * S], fill=color, width=w * S)
    if abs(x2 - x1) >= abs(y2 - y1):          # horizontal
        sgn = 1 if x2 > x1 else -1
        pts = [(x2, y2), (x2 - sgn * head, y2 - head * 0.6), (x2 - sgn * head, y2 + head * 0.6)]
    else:
        sgn = 1 if y2 > y1 else -1
        pts = [(x2, y2), (x2 - head * 0.6, y2 - sgn * head), (x2 + head * 0.6, y2 - sgn * head)]
    d.polygon([(a * S, b * S) for a, b in pts], fill=color)


def badge(cx, cy, n, color=INDIGO, r=22):
    d.ellipse([(cx - r) * S, (cy - r) * S, (cx + r) * S, (cy + r) * S], fill=color)
    text(cx, cy - 1, str(n), 28, "#FFFFFF", True, "mm")


# ------------------------------------------------------------------ title bar (horizontal gradient)
for xx in range(W * S):
    t = xx / (W * S)
    c = tuple(int(a + (b - a) * t) for a, b in zip((30, 27, 75), (79, 70, 229)))
    d.line([xx, 0, xx, 122 * S], fill=c)
text(40, 10, "HRAG: how it works", 56, "#FFFFFF", True)
text(40, 78, "An offline chatbot that answers each person only from the documents they are allowed to read", 29, "#C7D2FE")

# ------------------------------------------------------------------ 1. who uses it
text(40, 129, "1   WHO USES IT", 30, INDIGO, True)
roles = [("Employee", SKY, "Own department (internal), all public, and granted content"),
         ("Department head", GREEN, "Whole department; approves requests, makes grants"),
         ("Lab director", AMBER, "Whole lab; adds departments and people"),
         ("HQ", ROSE, "Everything; full audit log")]
x = 40
for title, col, desc in roles:
    rr(x, 168, 300, 200)
    d.rounded_rectangle([x * S, 168 * S, (x + 300) * S, (168 + 14) * S], radius=6 * S, fill=col)
    text(x + 18, 192, title, 33, INK, True)
    para(x + 18, 238, 266, desc, 28)
    x += 320
arrow(1300, 268, 1336, 268)
rr(1340, 168, 620, 200, "#FFFFFF", INDIGO, width=4)
text(1360, 184, "Desktop app (Windows, offline LAN)", 31, INDIGO, True)
para(1360, 232, 580, "Chat with clickable sources, upload, requests inbox, sharing (grants), admin, audit log, light and dark themes", 28)

# ------------------------------------------------------------------ 2. ask a question
text(40, 392, "2   ASK A QUESTION", 30, INDIGO, True)
text(400, 398, "the server decides what you may read BEFORE the AI sees anything", 27, MUTED)
steps = [("Work out access", "role, department, clearance and live grants"),
         ("Search readable text", "only allowed chunks: meaning plus keywords"),
         ("Double-check", "every chunk is re-checked by the permission engine"),
         ("Hidden matches", "labels and scores only, never the text"),
         ("AI writes answer", "from readable chunks only, on a local model"),
         ("Verify and save", "figures checked; chat and audit log saved")]
x = 40
for i, (t, s) in enumerate(steps, 1):
    rr(x, 436, 290, 218, "#FFFFFF", "#A5B4FC")
    badge(x + 34, 470, i)
    para(x + 70, 452, 212, t, 29, INK, True, 1.15)
    para(x + 18, 538, 262, s, 28)
    if i < len(steps):
        arrow(x + 292, 545, x + 326, 545, INDIGO, 6, 18)
    x += 328
text(40, 700, "RESULT:", 28, MUTED, True, "lm")
pills = [("Answered, with clickable sources", GREEN), ("Answered + 'more is restricted' notice", AMBER),
         ("RESTRICTED: Request access", ROSE), ("No match", "#64748B")]
x = 160
for label, col in pills:
    w = int(f(28, True).getlength(label) / S) + 44
    rr(x, 672, w, 58, col, col, 29, 1)
    text(x + w / 2, 701, label, 28, "#FFFFFF", True, "mm")
    x += w + 16

# ------------------------------------------------------------------ 3. upload
text(40, 766, "3   UPLOAD A DOCUMENT", 30, INDIGO, True)
ups = [("Check permission", "employees can never store confidential content"),
       ("Read the file", "PDF, Word or text; paragraphs and tables kept"),
       ("Split into chunks", "labels per file or paragraph; a chunk never mixes labels"),
       ("Embed and store", "local vectors, saved in the department's private store")]
x = 40
for i, (t, s) in enumerate(ups, 1):
    rr(x, 806, 450, 168, "#FFFFFF", "#A5B4FC")
    badge(x + 34, 840, i, VIOLET)
    text(x + 70, 826, t, 31, INK, True)
    para(x + 18, 878, 414, s, 28)
    if i < len(ups):
        arrow(x + 452, 890, x + 486, 890, VIOLET, 6, 18)
    x += 490

# ------------------------------------------------------------------ 4. rules and storage
text(40, 1008, "4   RULES AND STORAGE", 30, INDIGO, True)
# privacy levels
rr(40, 1048, 620, 424)
text(60, 1064, "Privacy levels (per file or paragraph)", 31, INK, True)
levels = [("Public", GREEN, "everyone in the organisation"),
          ("Internal", AMBER, "own department and its management"),
          ("Confidential", ROSE, "HOD, Director, HQ (or cleared staff)"),
          ("Dept-only", SLATE, "never shared by grants or the public tier")]
y = 1118
for name, col, desc in levels:
    rr(60, y, 200, 56, col, col, 28, 1)
    text(160, y + 28, name, 28, "#FFFFFF", True, "mm")
    para(278, y + 2, 372, desc, 28, MUTED, False, 1.12)
    y += 84
# sharing
rr(680, 1048, 650, 424)
text(700, 1064, "Sharing and control", 31, INK, True)
items = [("Grant", "an owner shares with another department or lab, by project and level, with optional expiry; "
                   "revoke any time."),
         ("Request access", "from a restricted reply; the owner approves, creating a grant."),
         ("Audit log", "every question, upload and decision.")]
y = 1116
for head, body in items:
    text(700, y, head, 28, INDIGO, True)
    y = para(700, y + 36, 610, body, 28, MUTED, False, 1.16) + 12
# storage
rr(1350, 1048, 610, 424)
text(1370, 1064, "One server PC, no internet", 31, INK, True)
rr(1370, 1116, 570, 150, "#EEF2FF", "#A5B4FC")
text(1388, 1128, "PostgreSQL", 29, INDIGO, True)
para(1388, 1166, 536, "shared tables (users, grants, chats, audit) and a private store per department", 27)
rr(1370, 1286, 570, 168, "#F5F3FF", "#C4B5FD")
text(1388, 1298, "Ollama (local AI)", 29, VIOLET, True)
para(1388, 1336, 536, "embedding model turns text into vectors; chat model writes the answers", 27)

out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "docs" / "images" / "hrag_overview.png"
out.parent.mkdir(parents=True, exist_ok=True)
img.resize((W, H), Image.LANCZOS).save(out, dpi=(300, 300))
print("written", out)
