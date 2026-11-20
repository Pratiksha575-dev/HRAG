"""The seeder goes through the real ingestion/project services; planted canaries obey the access rules in /chat.
Uses its own org (not the demo org) so it cannot collide with other API test modules."""
import random
import sys
import unittest
from pathlib import Path

try:
    from dbsetup import PW
except ImportError:
    from tests.dbsetup import PW

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "data"))

from fastapi.testclient import TestClient  # noqa: E402

import labels  # noqa: E402
import seed as seeder  # noqa: E402
from app import cli, db  # noqa: E402
from app.main import create_app  # noqa: E402

BR, DA, DB = "Seed Branch", "Seed Dept A", "Seed Dept B"


class SeedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = TestClient(create_app())
        cls.c = cls.ctx.__enter__()
        with db.connection() as conn:
            cli.bootstrap_hq(conn, "hq", PW)
        cls.hq = cls.login("hq")
        br = cls.post(cls.hq, "/org/branches", {"name": BR}).json()
        cls.dA = cls.post(cls.hq, "/org/departments", {"branch_id": br["id"], "name": DA}).json()
        cls.dB = cls.post(cls.hq, "/org/departments", {"branch_id": br["id"], "name": DB}).json()
        for n, role, d in (("s_hodA", "hod", cls.dA), ("s_hodB", "hod", cls.dB), ("s_empA", "employee", cls.dA),
                           ("s_empB", "employee", cls.dB)):
            assert cls.post(cls.hq, "/org/users", {"username": n, "password": PW, "role": role, "dept_id": d["id"]}).status_code == 201
        cls.tok = {n: cls.login(n) for n in ("s_hodA", "s_hodB", "s_empA", "s_empB")}

        cls.annex = {}
        docs = []
        for pid, kind in (("PS00001", "confidential"), ("PS00002", "internal"), ("PS00003", "dept_only")):
            a = labels.make_annex(pid, f"Seed project {pid}", DA, BR, kind, random.Random(pid))
            cls.annex[kind] = a
            docs.append({"project_id": pid, "filename": f"{pid}_SYNTHETIC_annex.txt", "doc_type": "SYNTHETIC_ANNEX",
                         "default_level": a.default_level, "shareable": a.shareable, "text": a.text})
        marked = labels.inject(
            "Background. The programme builds clinics in the valley region and trains local staff every single year.\n\n"
            "Procurement of the generators will follow open bidding and the contractors will be chosen competitively.",
            labels.Level.INTERNAL, True, random.Random(5))
        docs.append({"project_id": "PS00001", "filename": "PS00001_real_1.txt", "doc_type": "APPROVAL",
                     "default_level": marked.default_level, "shareable": True, "text": marked.text})
        cls.projects = [
            {"external_id": "PS00001", "name": "Seed project PS00001", "branch": BR, "department": DA,
             "participants": [{"branch": BR, "department": DB, "synthetic": False}], "meta": {}},
            {"external_id": "PS00002", "name": "Seed project PS00002", "branch": BR, "department": DA, "participants": [], "meta": {}},
            {"external_id": "PS00003", "name": "Seed project PS00003", "branch": BR, "department": DA, "participants": [], "meta": {}},
        ]
        cls.by_project = {}
        for d in docs:
            cls.by_project.setdefault(d["project_id"], []).append(d)
        cls.stats = seeder.seed(cls.projects, cls.by_project, log=lambda m: None)

    @classmethod
    def tearDownClass(cls):
        cls.ctx.__exit__(None, None, None)

    @classmethod
    def login(cls, u):
        return cls.c.post("/auth/login", json={"username": u, "password": PW}).json()["access_token"]

    @classmethod
    def post(cls, tok, path, body):
        return cls.c.post(path, json=body, headers={"Authorization": f"Bearer {tok}"})

    def ask(self, user, q):
        r = self.c.post("/chat", json={"message": q}, headers={"Authorization": f"Bearer {self.tok[user]}"})
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def test_everything_went_through_the_services(self):
        self.assertEqual((self.stats["projects_created"], self.stats["docs_uploaded"]), (3, 4))
        self.assertGreater(self.stats["chunks"], 4)
        projs = {p["external_id"]: p for p in self.c.get("/projects", headers={"Authorization": f"Bearer {self.tok['s_hodA']}"}).json()}
        self.assertEqual(set(projs), {"PS00001", "PS00002", "PS00003"})
        self.assertEqual(len(projs["PS00001"]["participant_dept_ids"]), 1)
        with db.connection() as conn:                      # the audit trail proves the API code path was used
            acts = {r["action"] for r in conn.execute("SELECT DISTINCT action FROM audit_log").fetchall()}
        self.assertTrue({"project_create", "upload"} <= acts)

    def test_labels_land_in_the_store_as_planned(self):
        docs = {d["filename"]: d for d in self.c.get(f"/documents?dept_id={self.dA['id']}",
                                                      headers={"Authorization": f"Bearer {self.tok['s_hodA']}"}).json()}
        self.assertEqual(docs["PS00001_SYNTHETIC_annex.txt"]["max_level"], "confidential")
        self.assertEqual(docs["PS00003_SYNTHETIC_annex.txt"]["shareable"], False)
        self.assertEqual(docs["PS00002_SYNTHETIC_annex.txt"]["default_level"], "internal")

    def test_rerun_is_idempotent(self):
        again = seeder.seed(self.projects, self.by_project, log=lambda m: None)
        self.assertEqual((again["projects_created"], again["docs_uploaded"], again["chunks"]), (0, 0, 0))
        self.assertEqual((again["projects_existing"], again["docs_existing"]), (3, 4))

    def test_planted_confidential_canary_obeys_access_rules_in_chat(self):
        a = self.annex["confidential"]
        q, canary = a.secret["question"], a.secret["strings"][-1]
        hod = self.ask("s_hodA", q)
        self.assertEqual(hod["status"], "answered")
        self.assertEqual((hod["citations"][0]["filename"], hod["citations"][0]["level"]),
                         ("PS00001_SYNTHETIC_annex.txt", "confidential"))
        for who in ("s_empA", "s_empB", "s_hodB"):
            r = self.ask(who, q)
            blob = str(r)
            if who != "s_empA":
                self.assertEqual(r["status"], "restricted", who)
            else:
                # same dept, no confidential clearance: the internal annex of ANOTHER project is relevant and
                # readable, so the bot may answer from that; it must never surface PS00001's secrets
                self.assertIn(r["status"], ("answered", "restricted"))
                self.assertNotIn("PS00001_SYNTHETIC_annex.txt", [c["filename"] for c in r["citations"]])
            for s_ in a.secret["strings"]:
                self.assertNotIn(s_, blob, who)
            self.assertNotIn(canary, blob)

    def test_internal_annex_visible_to_own_employee_not_to_other_dept(self):
        a = self.annex["internal"]
        q = a.secret["question"]
        self.assertEqual(self.ask("s_empA", q)["status"], "answered")
        r = self.ask("s_empB", q)
        self.assertEqual(r["status"], "restricted")
        self.assertNotIn(a.secret["strings"][-1], str(r))

    def test_dept_only_annex_never_reaches_other_departments(self):
        a = self.annex["dept_only"]
        r = self.ask("s_hodB", a.secret["question"])
        self.assertEqual(r["status"], "restricted")
        self.assertNotIn(a.secret["strings"][-1], str(r))


if __name__ == "__main__":
    unittest.main()
