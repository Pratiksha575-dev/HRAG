"""Own profile (name and designation), and the audit trail naming people with cluster / laboratory / department."""
import unittest

try:
    from dbsetup import PW
except ImportError:
    from tests.dbsetup import PW

from fastapi.testclient import TestClient  # noqa: E402

from app import cli, db  # noqa: E402
from app.main import create_app  # noqa: E402


class ProfileAuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = TestClient(create_app())
        cls.c = cls.ctx.__enter__()
        with db.connection() as conn:
            cli.bootstrap_hq(conn, "hq", PW)
        cls.hq = cls.login("hq")
        cluster = cls.post("/org/branches", {"name": "PA Cluster"})
        lab = cls.post("/org/branches", {"name": "PA Lab", "parent_id": cluster["id"], "kind": "laboratory"})
        cls.dept = cls.post("/org/departments", {"branch_id": lab["id"], "name": "PA Dept"})
        cls.post("/org/users", {"username": "pa_emp", "password": PW, "role": "employee", "dept_id": cls.dept["id"],
                                "full_name": "Asha Jain", "designation": "Scientist B"})
        cls.emp = cls.login("pa_emp")

    @classmethod
    def tearDownClass(cls):
        cls.ctx.__exit__(None, None, None)

    @staticmethod
    def h(tok):
        return {"Authorization": f"Bearer {tok}"}

    @classmethod
    def login(cls, u):
        return cls.c.post("/auth/login", json={"username": u, "password": PW}).json()["access_token"]

    @classmethod
    def post(cls, path, body):
        r = cls.c.post(path, json=body, headers=cls.h(cls.hq))
        assert r.status_code < 300, (path, r.text)
        return r.json()

    def test_me_carries_the_designation_and_the_full_place(self):
        me = self.c.get("/auth/me", headers=self.h(self.emp)).json()
        self.assertIn(me["designation"], ("Scientist B", "Scientist C", "Scientist D"))   # whichever test edited it first
        self.assertEqual(me["place"], "PA Cluster / PA Lab / PA Dept")

    def test_anyone_may_edit_their_own_name_and_designation_only(self):
        r = self.c.patch("/auth/me", json={"designation": "Scientist C"}, headers=self.h(self.emp))
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["designation"], "Scientist C")
        self.assertEqual(self.c.get("/auth/me", headers=self.h(self.emp)).json()["designation"], "Scientist C")
        # fields that decide access are not editable here: they are ignored
        r = self.c.patch("/auth/me", json={"role": "hq", "full_name": "Asha K. Jain"}, headers=self.h(self.emp))
        self.assertEqual(r.json()["role"], "employee")
        self.assertEqual(r.json()["full_name"], "Asha K. Jain")
        self.assertEqual(self.c.patch("/auth/me", json={}, headers=self.h(self.emp)).status_code, 422)

    def test_audit_names_the_person_with_title_and_place_and_the_account_with_where_it_is(self):
        self.c.patch("/auth/me", json={"designation": "Scientist D"}, headers=self.h(self.emp))
        rows = self.c.get("/audit?limit=200", headers=self.h(self.hq)).json()
        created = next(r for r in rows if r["action"] == "user_create" and "pa_emp" in r["summary"])
        self.assertIn("PA Cluster / PA Lab / PA Dept", created["summary"])
        mine = next(r for r in rows if r["action"] == "user_update" and r["username"] == "pa_emp")
        self.assertEqual(mine["designation"], "Scientist D")
        self.assertEqual(mine["place"], "PA Cluster / PA Lab / PA Dept")
        self.assertIn("Asha", mine["summary"])


if __name__ == "__main__":
    unittest.main()
