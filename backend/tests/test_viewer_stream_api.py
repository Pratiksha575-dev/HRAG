"""Streaming chat (/chat/stream) and the access-checked document/source viewer (/documents/{id}/view)."""
import json
import unittest

try:
    from dbsetup import PW
except ImportError:
    from tests.dbsetup import PW

from fastapi.testclient import TestClient  # noqa: E402

from app import cli, db  # noqa: E402
from app.main import create_app  # noqa: E402

DOC = (
    "Zephyr turbine calibration schedule covers quarterly inspections of the northern ridge.\n\n"
    "[[CONFIDENTIAL]]Zephyr turbine secret reserve price is HUSHPRICE-4412 per unit.[[/CONFIDENTIAL]]\n\n"
    "[[DEPT-ONLY]]Zephyr turbine staff rota is DEPTONLY-77 for the winter.[[/DEPT-ONLY]]\n\n"
    "Zephyr turbine maintenance logs are filed in the archive room every month."
)
Q = "Zephyr turbine calibration schedule northern ridge"


class ViewerStreamTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = TestClient(create_app())
        cls.c = cls.ctx.__enter__()
        with db.connection() as conn:
            cli.bootstrap_hq(conn, "hq", PW)
        cls.hq = cls.login("hq")
        mk = lambda path, body: cls.c.post(path, json=body, headers={"Authorization": f"Bearer {cls.hq}"}).json()
        br = mk("/org/branches", {"name": "View Branch"})
        cls.dA = mk("/org/departments", {"branch_id": br["id"], "name": "View Dept A"})
        cls.dB = mk("/org/departments", {"branch_id": br["id"], "name": "View Dept B"})
        for n, role, d in (("v_hodA", "hod", cls.dA), ("v_empA", "employee", cls.dA),
                           ("v_hodB", "hod", cls.dB), ("v_empB", "employee", cls.dB)):
            r = cls.c.post("/org/users", json={"username": n, "password": PW, "role": role, "dept_id": d["id"]},
                           headers={"Authorization": f"Bearer {cls.hq}"})
            assert r.status_code == 201, r.text
        cls.tok = {n: cls.login(n) for n in ("v_hodA", "v_empA", "v_hodB", "v_empB")}
        r = cls.c.post("/documents", files={"file": ("zephyr.txt", DOC.encode(), "text/plain")},
                       data={"dept_id": cls.dA["id"], "default_level": "internal"},
                       headers={"Authorization": f"Bearer {cls.tok['v_hodA']}"})
        assert r.status_code == 201, r.text
        cls.doc_id = r.json()["id"]

    @classmethod
    def tearDownClass(cls):
        cls.ctx.__exit__(None, None, None)

    @classmethod
    def login(cls, u):
        return cls.c.post("/auth/login", json={"username": u, "password": PW}).json()["access_token"]

    def h(self, who):
        return {"Authorization": f"Bearer {self.tok[who]}"}

    def view(self, who, chunk=None):
        q = f"?chunk={chunk}" if chunk is not None else ""
        return self.c.get(f"/documents/{self.doc_id}/view{q}", headers=self.h(who))

    # ------------------------------------------------------------------ viewer
    def test_hod_sees_everything(self):
        r = self.view("v_hodA")
        self.assertEqual(r.status_code, 200, r.text)
        blob = json.dumps(r.json())
        self.assertIn("HUSHPRICE-4412", blob)
        self.assertIn("DEPTONLY-77", blob)
        self.assertFalse(r.json()["has_restricted"])

    def test_employee_gets_restricted_marker_not_text(self):
        r = self.view("v_empA")
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        blob = json.dumps(body)
        self.assertNotIn("HUSHPRICE", blob)
        self.assertNotIn("confidential", blob.lower())          # not even the label of the hidden passage
        self.assertTrue(body["has_restricted"])
        marks = [p for p in body["passages"] if p.get("restricted")]
        self.assertEqual(len(marks), 1)
        self.assertEqual(set(marks[0]), {"restricted"})          # no text, level, id or length
        self.assertIn("DEPTONLY-77", blob)                        # own dept may read its dept-only content

    def test_other_department_cannot_open_it(self):
        self.assertEqual(self.view("v_empB").status_code, 404)
        self.assertEqual(self.view("v_hodB").status_code, 404)

    def test_unknown_document_404(self):
        r = self.c.get("/documents/00000000-0000-0000-0000-000000000000/view", headers=self.h("v_hodA"))
        self.assertEqual(r.status_code, 404)

    def test_requires_login(self):
        self.assertEqual(self.c.get(f"/documents/{self.doc_id}/view").status_code, 401)

    def test_grant_opens_shareable_only_and_revoke_closes_it(self):
        g = self.c.post("/grants", json={"grantor_dept_id": self.dA["id"], "grantee_type": "dept",
                                         "grantee_id": self.dB["id"], "max_level": "internal"},
                        headers=self.h("v_hodA"))
        self.assertEqual(g.status_code, 201, g.text)
        r = self.view("v_empB")
        self.assertEqual(r.status_code, 200, r.text)
        blob = json.dumps(r.json())
        self.assertIn("quarterly inspections", blob)              # shareable internal passage
        self.assertNotIn("HUSHPRICE", blob)                       # above the grant's level
        self.assertNotIn("DEPTONLY", blob)                        # dept-only never leaves the department
        rv = self.c.post(f"/grants/{g.json()['id']}/revoke", headers=self.h("v_hodA"))
        self.assertEqual(rv.status_code, 200, rv.text)
        self.assertEqual(self.view("v_empB").status_code, 404)    # immediate

    def test_cited_chunk_is_flagged(self):
        r = self.c.post("/chat", json={"message": Q}, headers=self.h("v_empA"))
        self.assertEqual(r.status_code, 200, r.text)
        cit = r.json()["citations"][0]
        v = self.view("v_empA", chunk=cit["chunk_id"]).json()
        cited = [p for p in v["passages"] if p.get("cited")]
        self.assertEqual(len(cited), 1)
        self.assertEqual(cited[0]["id"], cit["chunk_id"])

    # ------------------------------------------------------------------ streaming
    def stream(self, who, msg, session_id=None):
        body = {"message": msg}
        if session_id:
            body["session_id"] = session_id
        r = self.c.post("/chat/stream", json=body, headers=self.h(who))
        return r, [json.loads(x) for x in r.text.splitlines() if x.strip()]

    def test_stream_event_order_and_final_matches_plain_chat(self):
        r, ev = self.stream("v_empA", Q)
        self.assertEqual(r.status_code, 200)
        types = [e["type"] for e in ev]
        self.assertEqual(types[0], "stage")
        self.assertEqual(types.index("sources") < types.index("token") < types.index("final"), True)
        self.assertEqual(types[-1], "final")
        final = ev[-1]
        self.assertEqual(final["status"], "answered")
        self.assertTrue(final["session_id"] and final["message_id"])
        self.assertEqual(final["citations"], ev[types.index("sources")]["citations"])
        self.assertNotIn("HUSHPRICE", r.text)                     # nothing unauthorised, not even in drafts
        plain = self.c.post("/chat", json={"message": Q}, headers=self.h("v_empA")).json()
        self.assertEqual(final["answer"], plain["answer"])
        self.assertIn("timings_ms", plain)

    def test_stream_restricted_has_no_sources_or_tokens(self):
        _, ev = self.stream("v_empB", Q)                          # dept B has no access to dept A's doc
        types = [e["type"] for e in ev]
        self.assertNotIn("token", types)
        self.assertNotIn("sources", types)
        self.assertEqual(ev[-1]["status"], "restricted")
        self.assertNotIn("HUSHPRICE", json.dumps(ev))

    def test_stream_unknown_session_404(self):
        r = self.c.post("/chat/stream", json={"message": Q, "session_id": "00000000-0000-0000-0000-000000000000"},
                        headers=self.h("v_empA"))
        self.assertEqual(r.status_code, 404)

    def test_stream_other_users_session_404(self):
        _, ev = self.stream("v_empA", Q)
        sid = ev[-1]["session_id"]
        r = self.c.post("/chat/stream", json={"message": Q, "session_id": sid}, headers=self.h("v_hodA"))
        self.assertEqual(r.status_code, 404)

    def test_stream_requires_login(self):
        self.assertEqual(self.c.post("/chat/stream", json={"message": Q}).status_code, 401)


if __name__ == "__main__":
    unittest.main()
