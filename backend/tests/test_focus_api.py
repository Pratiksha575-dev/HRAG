"""Asking about ONE chosen document or project: it narrows the search and never widens what a person may read."""
import io
import json
import unittest
from unittest import mock

try:
    from dbsetup import PW
except ImportError:
    from tests.dbsetup import PW

from fastapi.testclient import TestClient  # noqa: E402

from app import cli, db  # noqa: E402
from app.llm import FakeLLM  # noqa: E402
from app.main import create_app  # noqa: E402

SECRET = "5550142"


class FocusTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = TestClient(create_app())
        cls.c = cls.ctx.__enter__()
        with db.connection() as conn:
            cli.bootstrap_hq(conn, "hq", PW)
        cls.hq = cls.login("hq")
        mk = lambda path, body: cls.post(cls.hq, path, body).json()
        cls.b = mk("/org/branches", {"name": "Focus Branch"})
        cls.dA = mk("/org/departments", {"branch_id": cls.b["id"], "name": "Focus Alpha"})
        cls.dB = mk("/org/departments", {"branch_id": cls.b["id"], "name": "Focus Beta"})
        for n, role, kw in [("f_hodA", "hod", {"dept_id": cls.dA["id"]}), ("f_empA", "employee", {"dept_id": cls.dA["id"]}),
                            ("f_hodB", "hod", {"dept_id": cls.dB["id"]})]:
            assert cls.post(cls.hq, "/org/users", {"username": n, "password": PW, "role": role, **kw}).status_code == 201
        cls.tok = {n: cls.login(n) for n in ("f_hodA", "f_empA", "f_hodB")}
        cls.proj = cls.post(cls.tok["f_hodA"], "/projects", {"name": "Falcon Wing Study", "owner_dept_id": cls.dA["id"]}).json()
        cls.pen = cls.post(cls.tok["f_hodA"], "/projects", {"name": "Pelican Hull Study", "owner_dept_id": cls.dA["id"]}).json()
        cls.d_open = cls.upload("f_hodA", cls.dA, "The Falcon wing test measured a lift of 41 units in the tunnel.", "falcon_open.txt",
                                project_id=cls.proj["id"])
        cls.d_secret = cls.upload("f_hodA", cls.dA, f"The Falcon wing patent fee is {SECRET} rupees.", "falcon_fee.txt",
                                  default_level="confidential", project_id=cls.proj["id"])
        cls.d_other = cls.upload("f_hodA", cls.dA, "The Pelican hull test measured a drag of 77 units in the basin.", "pelican.txt",
                                 project_id=cls.pen["id"])
        cls.d_beta = cls.upload("f_hodB", cls.dB, "Beta department gearbox torque is 63 units on the bench.", "beta.txt")

    @classmethod
    def tearDownClass(cls):
        cls.ctx.__exit__(None, None, None)

    @classmethod
    def h(cls, tok):
        return {"Authorization": f"Bearer {tok}"}

    @classmethod
    def login(cls, u):
        r = cls.c.post("/auth/login", json={"username": u, "password": PW})
        assert r.status_code == 200, r.text
        return r.json()["access_token"]

    @classmethod
    def post(cls, tok, path, body):
        return cls.c.post(path, json=body, headers=cls.h(tok))

    @classmethod
    def upload(cls, user, dept, text, name, **form):
        data = {"dept_id": dept["id"], **{k: str(v) for k, v in form.items()}}
        r = cls.c.post("/documents", data=data, files={"file": (name, io.BytesIO(text.encode()))}, headers=cls.h(cls.tok[user]))
        assert r.status_code == 201, r.text
        return r.json()["id"]

    def ask(self, user, question, focus=None):
        llm = FakeLLM()
        body = {"message": question, **({"focus": focus} if focus else {})}      # one choice or a list: both are accepted
        with mock.patch("app.chat_service.get_llm", return_value=llm):
            return self.c.post("/chat", json=body, headers=self.h(self.tok[user]))

    def test_a_chosen_document_is_the_only_source(self):
        r = self.ask("f_hodA", "What was measured in the test?", {"kind": "document", "id": self.d_other}).json()
        self.assertEqual(r["status"], "answered")
        self.assertEqual({c["filename"] for c in r["citations"]}, {"pelican.txt"})
        r = self.ask("f_hodA", "What was measured in the test?", {"kind": "document", "id": self.d_open}).json()
        self.assertEqual({c["filename"] for c in r["citations"]}, {"falcon_open.txt"})

    def test_a_chosen_project_keeps_to_that_project(self):
        r = self.ask("f_hodA", "What was measured in the test?", {"kind": "project", "id": self.pen["id"]}).json()
        self.assertEqual({c["filename"] for c in r["citations"]}, {"pelican.txt"})
        r = self.ask("f_hodA", "What was measured in the test?", {"kind": "project", "id": self.proj["id"]}).json()
        self.assertTrue({c["filename"] for c in r["citations"]} <= {"falcon_open.txt", "falcon_fee.txt"})
        self.assertNotIn("pelican.txt", {c["filename"] for c in r["citations"]})

    def test_choosing_never_widens_access(self):
        # an employee asks inside a confidential document of their own department, and inside another department's file
        for focus in ({"kind": "document", "id": self.d_secret}, {"kind": "project", "id": self.proj["id"]}):
            r = self.ask("f_empA", "What is the patent fee for the Falcon wing?", focus).json()
            self.assertNotIn(SECRET, json.dumps(r))
            self.assertNotIn("falcon_fee.txt", json.dumps(r["citations"]))
        r = self.ask("f_empA", "What is the gearbox torque?", {"kind": "document", "id": self.d_beta}).json()
        self.assertNotIn("63", r["answer"])
        self.assertEqual(r["citations"], [])
        self.assertEqual(r["status"], "restricted")            # it exists, but not for them: the department is named, no text

    def test_files_and_projects_can_be_chosen_together(self):
        both = [{"kind": "document", "id": self.d_other}, {"kind": "project", "id": self.proj["id"]}]
        r = self.ask("f_hodA", "What was measured in the test?", both).json()
        names = {c["filename"] for c in r["citations"]}
        self.assertTrue(names <= {"pelican.txt", "falcon_open.txt", "falcon_fee.txt"})
        self.assertNotIn("beta.txt", names)
        two = [{"kind": "document", "id": self.d_open}, {"kind": "document", "id": self.d_other}]
        r = self.ask("f_hodA", "What was measured in the test?", two).json()
        self.assertEqual({c["filename"] for c in r["citations"]}, {"falcon_open.txt", "pelican.txt"})

    def test_one_bad_choice_in_a_list_is_not_found_and_access_is_not_widened(self):
        bad = [{"kind": "document", "id": self.d_open}, {"kind": "project", "id": "00000000-0000-0000-0000-000000000000"}]
        self.assertEqual(self.ask("f_hodA", "anything", bad).status_code, 404)
        mixed = [{"kind": "document", "id": self.d_secret}, {"kind": "document", "id": self.d_open}]
        r = self.ask("f_empA", "What is the patent fee for the Falcon wing?", mixed).json()
        self.assertNotIn(SECRET, json.dumps(r))
        self.assertNotIn("falcon_fee.txt", json.dumps(r["citations"]))

    def test_a_document_the_hod_may_read_is_answered(self):
        r = self.ask("f_hodA", "What is the patent fee?", {"kind": "document", "id": self.d_secret}).json()
        self.assertEqual(r["status"], "answered")
        self.assertIn(SECRET, r["answer"])

    def test_an_empty_project_is_said_to_be_empty(self):
        empty = self.post(self.tok["f_hodA"], "/projects",
                          {"name": "Heron Mast Study", "owner_dept_id": self.dA["id"]}).json()
        for question in ("explain me about this project in detail", "What was measured in the test?"):
            r = self.ask("f_hodA", question, {"kind": "project", "id": empty["id"]}).json()
            self.assertEqual(r["status"], "no_match", question)
            self.assertIn("**Heron Mast Study** has no documents yet", r["answer"])
            self.assertIn("owned by Focus Branch / Focus Alpha", r["answer"])

    def test_a_project_with_only_hidden_files_is_not_called_empty(self):
        closed = self.post(self.tok["f_hodA"], "/projects",
                           {"name": "Egret Keel Study", "owner_dept_id": self.dA["id"]}).json()
        self.upload("f_hodA", self.dA, "The Egret keel fee is 88123 rupees.", "egret.txt",
                    default_level="confidential", project_id=closed["id"])
        r = self.ask("f_empA", "What is the keel fee?", {"kind": "project", "id": closed["id"]}).json()
        self.assertEqual(r["status"], "restricted")
        self.assertNotIn("88123", json.dumps(r))

    def test_file_counts_hold_only_what_the_person_may_read(self):
        counts = lambda user: self.c.get("/documents/project-counts", headers=self.h(self.tok[user])).json()
        self.assertEqual(counts("f_hodA")[self.proj["id"]], 2)
        self.assertEqual(counts("f_empA")[self.proj["id"]], 1)          # not the confidential file
        self.assertNotIn(self.proj["id"], counts("f_hodB"))

    def test_unknown_ids_are_not_found(self):
        for kind in ("document", "project"):
            r = self.ask("f_hodA", "anything", {"kind": kind, "id": "00000000-0000-0000-0000-000000000000"})
            self.assertEqual(r.status_code, 404)
        self.assertEqual(self.ask("f_hodA", "anything", {"kind": "folder", "id": self.d_open}).status_code, 422)

    def test_the_choice_is_recorded_in_the_audit_log_without_text(self):
        self.ask("f_hodA", "What was measured in the test?", {"kind": "document", "id": self.d_open})
        rows = self.c.get("/audit?limit=50", headers=self.h(self.hq)).json()
        blob = json.dumps(rows)
        self.assertIn(self.d_open, blob)
        self.assertNotIn("lift of 41", blob)

    def test_stream_accepts_the_choice(self):
        llm = FakeLLM()
        with mock.patch("app.chat_service.get_llm", return_value=llm):
            r = self.c.post("/chat/stream", json={"message": "What was measured in the test?",
                                                  "focus": {"kind": "document", "id": self.d_other}}, headers=self.h(self.tok["f_hodA"]))
        events = [json.loads(x) for x in r.text.splitlines() if x]
        final = next(e for e in events if e["type"] == "final")
        self.assertEqual({c["filename"] for c in final["citations"]}, {"pelican.txt"})


if __name__ == "__main__":
    unittest.main()
