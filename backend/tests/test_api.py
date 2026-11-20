"""Integration tests against a real PostgreSQL.

Two ways to provide one:
  1. Set HRAG_TEST_DATABASE_URL to a SCRATCH database whose name ends in "_test"
     (it is wiped at the start of every run), e.g.
       postgresql://postgres:PASSWORD@localhost:5432/hrag_test
  2. Or install `pgserver` (Linux/macOS) for a throw-away server.
If neither is available this module is skipped.
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import psycopg  # noqa: E402
from psycopg.conninfo import conninfo_to_dict  # noqa: E402


def _reset_scratch_db(url: str) -> None:
    dbname = conninfo_to_dict(url).get("dbname", "")
    if not dbname.endswith("_test"):
        raise SystemExit(f"Refusing to wipe database '{dbname}': name must end with _test")
    with psycopg.connect(url, autocommit=True) as conn:
        for (schema,) in conn.execute(
            "SELECT schema_name FROM information_schema.schemata WHERE schema_name LIKE 'leaf\\_%'"
        ).fetchall():
            conn.execute(f'DROP SCHEMA "{schema}" CASCADE')
        conn.execute("DROP SCHEMA public CASCADE")
        conn.execute("CREATE SCHEMA public")


_url = os.environ.get("HRAG_TEST_DATABASE_URL")
if _url:
    _reset_scratch_db(_url)
else:
    try:
        import pgserver
    except ImportError:
        raise unittest.SkipTest(
            "No test database: set HRAG_TEST_DATABASE_URL (database name ending _test) "
            "or install pgserver"
        )
    _tmp = tempfile.TemporaryDirectory()
    _srv = pgserver.get_server(Path(_tmp.name) / "pg", cleanup_mode="stop")
    _url = _srv.get_uri()

os.environ["HRAG_DATABASE_URL"] = _url
os.environ["HRAG_ENV"] = "dev"

from fastapi.testclient import TestClient  # noqa: E402

from app import cli, db  # noqa: E402
from app.main import create_app  # noqa: E402

PW = "Passw0rd-test"


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = TestClient(create_app())
        cls.c = cls.ctx.__enter__()          # runs lifespan: pool + migrations
        with db.connection() as conn:
            cli.bootstrap_hq(conn, "hq", PW)
        cls.hq = cls.login("hq")
        # org: branches A, B; depts A-health, A-energy, B-health
        cls.bA = cls.post(cls.hq, "/org/branches", {"name": "Branch A"}).json()
        cls.bB = cls.post(cls.hq, "/org/branches", {"name": "Branch B"}).json()
        cls.dAh = cls.post(cls.hq, "/org/departments", {"branch_id": cls.bA["id"], "name": "Health"}).json()
        cls.dAe = cls.post(cls.hq, "/org/departments", {"branch_id": cls.bA["id"], "name": "Energy"}).json()
        cls.dBh = cls.post(cls.hq, "/org/departments", {"branch_id": cls.bB["id"], "name": "Health"}).json()
        cls.user("dirA", "director", branch=cls.bA["id"])
        cls.user("dirB", "director", branch=cls.bB["id"])
        cls.user("hodAh", "hod", dept=cls.dAh["id"])
        cls.user("empAh", "employee", dept=cls.dAh["id"])
        cls.user("empBh", "employee", dept=cls.dBh["id"])
        cls.tok = {n: cls.login(n) for n in ("dirA", "dirB", "hodAh", "empAh", "empBh")}

    @classmethod
    def tearDownClass(cls):
        cls.ctx.__exit__(None, None, None)

    # helpers
    @classmethod
    def login(cls, username, password=PW):
        r = cls.c.post("/auth/login", json={"username": username, "password": password})
        assert r.status_code == 200, r.text
        return r.json()["access_token"]

    @classmethod
    def post(cls, token, path, body):
        return cls.c.post(path, json=body, headers={"Authorization": f"Bearer {token}"})

    @classmethod
    def user(cls, name, role, branch=None, dept=None, token=None):
        r = cls.post(token or cls.hq, "/org/users",
                     {"username": name, "password": PW, "role": role,
                      "branch_id": branch, "dept_id": dept})
        assert r.status_code == 201, r.text
        return r.json()

    def get(self, token, path):
        return self.c.get(path, headers={"Authorization": f"Bearer {token}"})

    # ---- auth
    def test_login_failures_and_me(self):
        self.assertEqual(self.c.post("/auth/login", json={"username": "hq", "password": "bad"}).status_code, 401)
        self.assertEqual(self.c.post("/auth/login", json={"username": "nobody", "password": PW}).status_code, 401)
        me = self.get(self.tok["empAh"], "/auth/me").json()
        self.assertEqual(me["username"], "empAh")
        self.assertNotIn("password_hash", me)

    def test_missing_or_bad_token(self):
        self.assertEqual(self.c.get("/auth/me").status_code, 401)
        self.assertEqual(self.get("garbage.token.value", "/auth/me").status_code, 401)

    def test_change_password(self):
        self.user("pwuser", "employee", dept=self.dAh["id"], token=self.tok["hodAh"])
        t = self.login("pwuser")
        r = self.post(t, "/auth/change-password", {"old_password": "wrong-old", "new_password": "NewPassw0rd!"})
        self.assertEqual(r.status_code, 400)
        r = self.post(t, "/auth/change-password", {"old_password": PW, "new_password": "NewPassw0rd!"})
        self.assertEqual(r.status_code, 204)
        self.login("pwuser", "NewPassw0rd!")

    # ---- org structure
    def test_department_creation_provisions_isolated_schema(self):
        schema = self.dAh["rag_schema"]
        self.assertTrue(schema.startswith("leaf_"))
        with db.connection() as conn:
            r = conn.execute(
                "SELECT count(*) AS n FROM information_schema.tables "
                "WHERE table_schema = %s AND table_name = 'chunks'", (schema,)
            ).fetchone()
        self.assertEqual(r["n"], 1)
        self.assertNotEqual(self.dAh["rag_schema"], self.dBh["rag_schema"])

    def test_director_department_authority(self):
        ok = self.post(self.tok["dirA"], "/org/departments", {"branch_id": self.bA["id"], "name": "Water"})
        self.assertEqual(ok.status_code, 201)
        bad = self.post(self.tok["dirA"], "/org/departments", {"branch_id": self.bB["id"], "name": "Water"})
        self.assertEqual(bad.status_code, 403)
        dup = self.post(self.tok["dirA"], "/org/departments", {"branch_id": self.bA["id"], "name": "Water"})
        self.assertEqual(dup.status_code, 409)

    def test_only_hq_creates_branches(self):
        self.assertEqual(self.post(self.tok["dirA"], "/org/branches", {"name": "X1"}).status_code, 403)

    def test_tree_is_scoped(self):
        hq_tree = self.get(self.hq, "/org/tree").json()
        self.assertGreaterEqual(len(hq_tree), 2)
        dir_tree = self.get(self.tok["dirA"], "/org/tree").json()
        self.assertEqual([b["name"] for b in dir_tree], ["Branch A"])
        emp_tree = self.get(self.tok["empAh"], "/org/tree").json()
        self.assertEqual(len(emp_tree), 1)
        self.assertEqual([d["name"] for d in emp_tree[0]["departments"]], ["Health"])

    # ---- users
    def test_role_authority_for_user_creation(self):
        # director may create HOD/employee in own branch, not other branch
        self.assertEqual(self.post(self.tok["dirA"], "/org/users",
            {"username": "empAe1", "password": PW, "role": "employee", "dept_id": self.dAe["id"]}).status_code, 201)
        self.assertEqual(self.post(self.tok["dirA"], "/org/users",
            {"username": "empBx", "password": PW, "role": "employee", "dept_id": self.dBh["id"]}).status_code, 403)
        # director cannot create directors or HQ
        self.assertEqual(self.post(self.tok["dirA"], "/org/users",
            {"username": "dirA2", "password": PW, "role": "director", "branch_id": self.bA["id"]}).status_code, 403)
        # HOD: only employees in own dept
        h = self.tok["hodAh"]
        self.assertEqual(self.post(h, "/org/users",
            {"username": "empAh2", "password": PW, "role": "employee", "dept_id": self.dAh["id"]}).status_code, 201)
        self.assertEqual(self.post(h, "/org/users",
            {"username": "hodX", "password": PW, "role": "hod", "dept_id": self.dAh["id"]}).status_code, 403)
        self.assertEqual(self.post(h, "/org/users",
            {"username": "empAe2", "password": PW, "role": "employee", "dept_id": self.dAe["id"]}).status_code, 403)
        # employee cannot create anyone
        self.assertEqual(self.post(self.tok["empAh"], "/org/users",
            {"username": "zzz", "password": PW, "role": "employee", "dept_id": self.dAh["id"]}).status_code, 403)

    def test_one_hod_per_department_and_duplicate_username(self):
        r = self.post(self.tok["dirA"], "/org/users",
            {"username": "hodAh-second", "password": PW, "role": "hod", "dept_id": self.dAh["id"]})
        self.assertEqual(r.status_code, 409)
        r = self.post(self.hq, "/org/users",
            {"username": "empAh", "password": PW, "role": "employee", "dept_id": self.dAh["id"]})
        self.assertEqual(r.status_code, 409)

    def test_weak_password_rejected(self):
        r = self.post(self.hq, "/org/users",
            {"username": "weak1", "password": "short", "role": "employee", "dept_id": self.dAh["id"]})
        self.assertEqual(r.status_code, 422)

    def test_user_listing_scoped(self):
        names = lambda t: {u["username"] for u in self.get(t, "/org/users").json()}
        self.assertIn("empBh", names(self.hq))
        self.assertNotIn("empBh", names(self.tok["dirA"]))
        self.assertNotIn("dirA", names(self.tok["hodAh"]))
        self.assertEqual(self.get(self.tok["empAh"], "/org/users").status_code, 403)

    def test_deactivation_blocks_login_and_existing_token(self):
        u = self.user("victim", "employee", dept=self.dAh["id"], token=self.tok["hodAh"])
        t = self.login("victim")
        r = self.c.patch(f"/org/users/{u['id']}", json={"is_active": False},
                         headers={"Authorization": f"Bearer {self.tok['hodAh']}"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.c.post("/auth/login", json={"username": "victim", "password": PW}).status_code, 401)
        self.assertEqual(self.get(t, "/auth/me").status_code, 401)

    def test_cannot_manage_outside_scope_or_self(self):
        other = self.get(self.hq, "/org/users").json()
        empBh = next(u for u in other if u["username"] == "empBh")
        r = self.c.patch(f"/org/users/{empBh['id']}", json={"is_active": False},
                         headers={"Authorization": f"Bearer {self.tok['hodAh']}"})
        self.assertEqual(r.status_code, 403)
        me = self.get(self.hq, "/auth/me").json()
        r = self.c.patch(f"/org/users/{me['id']}", json={"is_active": False},
                         headers={"Authorization": f"Bearer {self.hq}"})
        self.assertEqual(r.status_code, 403)

    def test_seed_demo_is_5x7_and_idempotent(self):
        with db.connection() as conn:
            first = cli.seed_demo(conn, PW)
            second = cli.seed_demo(conn, PW)
            nb = conn.execute("SELECT count(*) AS n FROM branches WHERE name IN (%s,%s,%s,%s,%s)",
                              tuple(cli.DEMO_BRANCHES)).fetchone()["n"]
            nd = conn.execute("SELECT count(*) AS n FROM departments d JOIN branches b ON b.id=d.branch_id "
                              "WHERE b.name = ANY(%s)", (cli.DEMO_BRANCHES,)).fetchone()["n"]
            ns = conn.execute("SELECT count(*) AS n FROM information_schema.schemata "
                              "WHERE schema_name LIKE 'leaf_%%'").fetchone()["n"]
        self.assertEqual((first["branches"], first["departments"], first["users"]), (5, 35, 5 + 35 + 70))
        self.assertEqual(second, {"branches": 0, "departments": 0, "users": 0})
        self.assertEqual((nb, nd), (5, 35))
        self.assertGreaterEqual(ns, 35)


if __name__ == "__main__":
    unittest.main()
