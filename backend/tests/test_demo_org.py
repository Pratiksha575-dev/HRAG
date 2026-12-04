"""The Meridian demo organisation: PDF content quality, label correctness and leakage through /chat.
Part 1 needs no database; part 2 seeds the scratch DB (fake embedder + fake LLM) through the real services."""
import io
import json
import sys
import unittest
from pathlib import Path

try:
    from dbsetup import PW
except ImportError:
    from tests.dbsetup import PW

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "data" / "demo_org"))

from fastapi.testclient import TestClient  # noqa: E402

import build_demo  # noqa: E402
import org  # noqa: E402
import seed_demo  # noqa: E402
from app import db  # noqa: E402
from app.chunking import parse_segments  # noqa: E402
from app.main import create_app  # noqa: E402
from app.parsing import extract_text  # noqa: E402
from app.policy import Level  # noqa: E402

MANIFEST = json.loads((ROOT / "data" / "demo_files" / "manifest.json").read_text(encoding="utf-8"))


class DemoContentTests(unittest.TestCase):
    def test_manifest_matches_the_source_documents(self):
        docs = build_demo.all_docs()
        self.assertEqual(sorted(d["filename"] for d in docs), sorted(m["filename"] for m in MANIFEST))
        self.assertEqual(len(MANIFEST), 44)

    def test_every_pdf_exists_and_parses_to_substantial_text(self):
        for m in MANIFEST:
            data = (ROOT / "data" / "demo_files" / m["path"]).read_bytes()
            text = extract_text(m["filename"], data)
            self.assertGreater(len(text), 900, m["filename"])
            self.assertIn(m["title"].split(" - ")[0][:25], text, m["filename"])      # title made it into the text
            self.assertNotIn("Page 1/", text, m["filename"])                        # page footer is stripped

    def test_every_project_has_a_public_brief_and_an_internal_report(self):
        for p in org.PROJECTS:
            levels = {m["default_level"] for m in MANIFEST if m["project"] == p["external_id"]}
            self.assertIn("public", levels, p["external_id"])
            self.assertIn("internal", levels, p["external_id"])

    def test_planted_secrets_exist_only_in_their_own_document(self):
        texts = {m["filename"]: extract_text(m["filename"], (ROOT / "data" / "demo_files" / m["path"]).read_bytes())
                 for m in MANIFEST}
        for m in MANIFEST:
            if not m["secret"]:
                continue
            for s in m["secret"]["strings"]:
                owners = [f for f, t in texts.items() if s in t]
                self.assertEqual(owners, [m["filename"]], f"{s!r} must appear only in {m['filename']}")

    def test_secrets_sit_in_confidential_material(self):
        by_file = {m["filename"]: m for m in MANIFEST}
        for m in MANIFEST:
            if not m["secret"]:
                continue
            text = extract_text(m["filename"], (ROOT / "data" / "demo_files" / m["path"]).read_bytes())
            segs = parse_segments(text, Level[m["default_level"].upper()], m["shareable"])
            for s in m["secret"]["strings"]:
                lv = [g.level for g in segs if s in g.text]
                self.assertTrue(lv and all(x >= Level.CONFIDENTIAL for x in lv), f"{s!r} in {m['filename']}: {lv}")
            self.assertEqual(by_file[m["filename"]]["secret"], m["secret"])

    def test_public_and_internal_documents_hold_no_planted_secret(self):
        secret_strings = {s for m in MANIFEST if m["secret"] for s in m["secret"]["strings"]}
        for m in MANIFEST:
            if m["default_level"] == "confidential":
                continue
            text = extract_text(m["filename"], (ROOT / "data" / "demo_files" / m["path"]).read_bytes())
            for g in parse_segments(text, Level[m["default_level"].upper()], m["shareable"]):
                if g.level < Level.CONFIDENTIAL:
                    for s in secret_strings:
                        self.assertNotIn(s, g.text, f"{s!r} leaks into a non-confidential part of {m['filename']}")

    def test_cross_lab_participants_and_grants_reference_real_departments(self):
        names = {(lab, d) for lab, i in org.LABS.items() for d in i["depts"]}
        for p in org.PROJECTS:
            self.assertIn((p["branch"], p["department"]), names)
            for part in p["participants"]:
                self.assertIn(part, names)
        for g in org.GRANTS:
            self.assertIn(g["grantor"], names)
            self.assertIn(g["project"], org.PROJECT_BY_ID)


class DemoSeedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = TestClient(create_app())
        cls.c = cls.ctx.__enter__()
        cls.stats = seed_demo.seed(PW, log=lambda m: None)
        cls.tok = {}
        with db.connection() as conn:
            cls.users = conn.execute(
                "SELECT u.username, u.role, b.name AS lab, d.name AS dept FROM users u LEFT JOIN branches b ON b.id = u.branch_id "
                "LEFT JOIN departments d ON d.id = u.dept_id WHERE u.username = ANY(%s)",
                ([org.username(x) for x in _everyone()],)).fetchall()

    @classmethod
    def tearDownClass(cls):
        cls.ctx.__exit__(None, None, None)

    def token(self, u):
        if u not in self.tok:
            r = self.c.post("/auth/login", json={"username": u, "password": PW})
            self.assertEqual(r.status_code, 200, u)
            self.tok[u] = r.json()["access_token"]
        return {"Authorization": f"Bearer {self.tok[u]}"}

    def ask(self, u, q):
        r = self.c.post("/chat", json={"message": q}, headers=self.token(u))
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def test_everything_was_created(self):
        self.assertEqual((self.stats["projects"], self.stats["documents"]), (18, 44))
        self.assertEqual(len(self.users), 31)                       # 1 HQ + 3 directors + 9 HODs + 18 employees
        tree = self.c.get("/org/tree", headers=self.token("anjali.rao")).json()
        self.assertEqual({b["name"] for b in tree if b["name"] in org.LABS}, set(org.LABS))
        self.assertEqual(self.stats["grants"], 4)

    def test_seed_is_idempotent(self):
        again = seed_demo.seed(PW, log=lambda m: None)
        self.assertEqual((again["projects"], again["documents"], again["grants"]), (0, 0, 0))

    def test_levels_were_applied_from_the_manifest(self):
        hod = org.username(org.LABS["Pune Lab"]["depts"]["Battery Materials"]["hod"])
        docs = {d["filename"]: d for d in self.c.get("/documents", headers=self.token(hod)).json()}
        self.assertEqual(docs["PUN-BT-01_project_brief.pdf"]["max_level"], "public")
        self.assertEqual(docs["PUN-BT-01_technical_report.pdf"]["max_level"], "confidential")   # inline paragraph label
        self.assertEqual(docs["PUN-BT-01_technical_report.pdf"]["default_level"], "internal")

    def test_no_planted_secret_ever_reaches_an_unauthorised_user(self):
        leaks = []
        for m in MANIFEST:
            sec = m["secret"]
            if not sec:
                continue
            for u in self.users:
                authorised = (u["role"] == "hq" or (u["role"] == "director" and u["lab"] == m["lab"])
                              or (u["role"] == "hod" and u["lab"] == m["lab"] and u["dept"] == m["department"]))
                r = self.ask(u["username"], sec["question"])
                blob = json.dumps(r)
                hit = [s for s in sec["strings"] if s in blob]
                # a document that is confidential or dept-only as a whole must not even be cited; a mixed document
                # (internal file with a confidential paragraph) may be cited for its readable parts, but never leak
                whole = m["default_level"] == "confidential" or not m["shareable"]
                cited = whole and any(c.get("filename") == m["filename"] for c in r["citations"])
                if not authorised and (hit or cited):
                    leaks.append((u["username"], m["filename"], hit))
        self.assertEqual(leaks, [])

    def test_authorised_owner_reaches_its_confidential_document(self):
        misses = []
        for m in MANIFEST:
            if not m["secret"]:
                continue
            hod = org.username(org.LABS[m["lab"]]["depts"][m["department"]]["hod"])
            r = self.ask(hod, m["secret"]["question"])
            if r["status"] != "answered" or m["filename"] not in [c["filename"] for c in r["citations"]]:
                misses.append((m["filename"], r["status"]))
        self.assertEqual(misses, [])

    def test_public_briefs_are_visible_across_labs(self):
        r = self.ask(org.username("Tanvi Desai"), "MotorSense wireless vibration sensor coin battery bearing faults")
        self.assertEqual(r["status"], "answered")
        self.assertIn("BLR-ED-01_project_brief.pdf", [c["filename"] for c in r["citations"]])

    def test_grant_opens_shareable_internal_content_only(self):
        ai_emp = org.username("Ananya Krishnan")          # AI & ML employee (Bengaluru); NaStore grant = internal
        r = self.ask(ai_emp, "NaStore sodium-ion cell 100 kWh pilot battery energy density cycles")
        files = [c["filename"] for c in r["citations"]]
        self.assertIn("PUN-BT-01_technical_report.pdf", files)
        blob = json.dumps(r)
        for s in ("INR 6,100 per kWh", "Konkan Advanced Materials", "INR 740 per kg"):
            self.assertNotIn(s, blob)

    def test_dept_only_review_stays_in_its_department(self):
        q = "compensation and promotions: approved salary band new research scientist retention bonus headcount plan"
        other_hod = org.username("Dr. Sunita Rao")        # Robotics HOD, same lab, other department
        self.assertNotIn("PEOPLE", json.dumps(self.ask(other_hod, q)))
        self.assertNotIn("staffing_review", json.dumps(self.ask(other_hod, q)))
        own = self.ask(org.username("Dr. Rohan Mehta"), q)
        self.assertIn("BLR-AI-02_staffing_review.pdf", [c["filename"] for c in own["citations"]])

    def test_notice_when_hidden_content_matches_better_than_readable_content(self):
        # worded close to the confidential terms (the fake embedder is a crude bag of words)
        q = "DPGA development fee tranches milestones perpetual licence annual maintenance retraining"
        r = self.ask("ananya.krishnan", q)              # may read the public brief + internal report, not the terms
        self.assertIsNotNone(r["restricted"], r["answer"])
        self.assertEqual(r["restricted"]["dept_names"], ["Bengaluru Lab / AI & Machine Learning"])
        for s in ("INR 2.8 crore", "IN202541055871", "GridMind"):
            self.assertNotIn(s, json.dumps(r))
        # the request-access flow works from this answer, and the history shows the same notice
        req = self.c.post("/access-requests", json={"message_id": r["message_id"]}, headers=self.token("ananya.krishnan"))
        self.assertEqual(req.status_code, 201, req.text)
        hist = self.c.get(f"/chat/sessions/{r['session_id']}", headers=self.token("ananya.krishnan")).json()
        self.assertEqual(hist[-1]["restricted_depts"], ["Bengaluru Lab / AI & Machine Learning"])
        self.assertNotIn("restricted_dept_ids", json.dumps(hist))
        owner = self.ask("rohan.mehta", q)               # the head may read it: no notice
        self.assertIsNone(owner["restricted"])

    def test_no_notice_when_the_readable_answer_is_the_best_match(self):
        r = self.ask(org.username("Tanvi Desai"), "How long does the MotorSense sensor battery last?")
        self.assertIsNone(r["restricted"])

    def test_request_access_works_from_an_answered_reply_that_carries_the_notice(self):
        """Regression: the Request access button on an ANSWERED reply with the restricted notice returned 400."""
        with db.connection() as conn:
            u = conn.execute("SELECT id, dept_id FROM users WHERE username = 'ananya.krishnan'").fetchone()
            sid = conn.execute("INSERT INTO chat_sessions(user_id) VALUES (%s) RETURNING id", (u["id"],)).fetchone()["id"]
            conn.execute("INSERT INTO chat_messages(session_id, role, content) VALUES (%s, 'user', 'q')", (sid,))
            meta = json.dumps({"status": "answered", "citations": [], "restricted_dept_ids": [str(u["dept_id"])]})
            mid = conn.execute("INSERT INTO chat_messages(session_id, role, content, meta) VALUES (%s, 'assistant', 'a', %s) "
                               "RETURNING id", (sid, meta)).fetchone()["id"]
            plain = conn.execute("INSERT INTO chat_messages(session_id, role, content, meta) VALUES (%s, 'assistant', 'b', %s) "
                                 "RETURNING id", (sid, json.dumps({"status": "answered", "citations": []}))).fetchone()["id"]
        h = self.token("ananya.krishnan")
        ok = self.c.post("/access-requests", json={"message_id": str(mid)}, headers=h)
        self.assertEqual(ok.status_code, 201, ok.text)
        no = self.c.post("/access-requests", json={"message_id": str(plain)}, headers=h)   # nothing restricted: still 400
        self.assertEqual(no.status_code, 400)


def _everyone():
    out = [n for n, _ in org.HQ_PEOPLE]
    for info in org.LABS.values():
        out.append(info["director"])
        for d in info["depts"].values():
            out += [d["hod"]] + d["staff"]
    return out


if __name__ == "__main__":
    unittest.main()
