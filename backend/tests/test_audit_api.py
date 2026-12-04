"""GET /audit: role-scoped, read-only."""
import unittest

try:
    from dbsetup import PW
except ImportError:
    from tests.dbsetup import PW

from fastapi.testclient import TestClient  # noqa: E402

from app import cli, db  # noqa: E402
from app.main import create_app  # noqa: E402


class AuditApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = TestClient(create_app())
        cls.c = cls.ctx.__enter__()
        with db.connection() as conn:
            cli.bootstrap_hq(conn, "hq", PW)
        cls.hq = cls.login("hq")
        mk = lambda path, body: cls.c.post(path, json=body, headers={"Authorization": f"Bearer {cls.hq}"}).json()
        b1, b2 = mk("/org/branches", {"name": "Audit B1"}), mk("/org/branches", {"name": "Audit B2"})
        d1 = mk("/org/departments", {"branch_id": b1["id"], "name": "Audit D1"})
        d2 = mk("/org/departments", {"branch_id": b2["id"], "name": "Audit D2"})
        for n, role, extra in (("a_dir1", "director", {"branch_id": b1["id"]}), ("a_hod1", "hod", {"dept_id": d1["id"]}),
                               ("a_emp1", "employee", {"dept_id": d1["id"]}), ("a_hod2", "hod", {"dept_id": d2["id"]})):
            r = cls.c.post("/org/users", json={"username": n, "password": PW, "role": role, **extra},
                           headers={"Authorization": f"Bearer {cls.hq}"})
            assert r.status_code == 201, r.text
        cls.tok = {n: cls.login(n) for n in ("a_dir1", "a_hod1", "a_emp1", "a_hod2")}

    @classmethod
    def tearDownClass(cls):
        cls.ctx.__exit__(None, None, None)

    @classmethod
    def login(cls, u):
        return cls.c.post("/auth/login", json={"username": u, "password": PW}).json()["access_token"]

    def get(self, tok, q=""):
        return self.c.get("/audit" + q, headers={"Authorization": f"Bearer {tok}"})

    def test_employee_forbidden(self):
        self.assertEqual(self.get(self.tok["a_emp1"]).status_code, 403)

    def test_scoping(self):
        names = lambda tok: {e["username"] for e in self.get(tok, "?limit=500").json()}
        hq = names(self.hq)
        self.assertTrue({"a_hod1", "a_hod2", "a_dir1"} <= hq)
        self.assertEqual(names(self.tok["a_dir1"]) - {None}, {"a_dir1", "a_hod1", "a_emp1"})
        self.assertEqual(names(self.tok["a_hod1"]) - {None}, {"a_hod1", "a_emp1"})

    def test_entries_are_told_in_plain_words(self):
        h = lambda tok: {"Authorization": f"Bearer {tok}"}
        tree = self.c.get("/org/tree", headers=h(self.hq)).json()
        d1, d2 = (next(d for u in tree for d in u["departments"] if d["name"] == n) for n in ("Audit D1", "Audit D2"))
        r = self.c.post("/documents", files={"file": ("otherside_notice.txt", b"Visiting hours of the audit annex.", "text/plain")},
                        data={"dept_id": d2["id"], "default_level": "public"}, headers=h(self.tok["a_hod2"]))
        self.assertEqual(r.status_code, 201, r.text)
        # an Institute-wide document is readable by every later test module too, so it must not outlive this test
        self.addCleanup(self.c.delete, f"/documents/{r.json()['id']}", headers=h(self.tok["a_hod2"]))
        view = self.c.get(f"/documents/{r.json()['id']}/view", headers=h(self.tok["a_emp1"]))
        self.assertEqual(view.status_code, 200, view.text)
        g = self.c.post("/grants", json={"grantor_dept_id": d1["id"], "grantee_type": "dept", "grantee_id": d2["id"],
                                         "max_level": "internal"}, headers=h(self.tok["a_hod1"]))
        self.assertEqual(g.status_code, 201, g.text)
        self.addCleanup(self.c.post, f"/grants/{g.json()['id']}/revoke", headers=h(self.tok["a_hod1"]))
        said = lambda tok, action: self.get(tok, f"?action={action}&limit=500").json()[0]
        grant = said(self.tok["a_hod1"], "grant_create")
        self.assertEqual(grant["summary"], "Shared content of Audit B1 / Audit D1 with Audit B2 / Audit D2")
        self.assertIn("no end date", grant["facts"])
        # the file name of another department's document is only looked up for someone who manages that department
        self.assertEqual(said(self.tok["a_hod1"], "document_view")["summary"], "Opened a document of Audit B2 / Audit D2")
        self.assertEqual(said(self.hq, "document_view")["summary"], "Opened “otherside_notice.txt”")
        for e in self.get(self.hq, "?limit=500").json():
            self.assertNotRegex(e["summary"] + " ".join(e["facts"]), r"[0-9a-f]{8}-[0-9a-f]{4}|[{}]", e["action"])

    def test_filter_and_paging(self):
        r = self.get(self.hq, "?action=login&limit=2").json()
        self.assertLessEqual(len(r), 2)
        self.assertTrue(all(e["action"] == "login" for e in r))
        self.assertEqual(self.get(self.hq, "?limit=0").status_code, 422)

    def test_reply_leaves_permission_lists_in_the_database(self):
        for e in self.get(self.hq, "?limit=500").json():
            self.assertFalse({"scope", "chunk_ids"} & set(e), e["action"])


if __name__ == "__main__":
    unittest.main()
