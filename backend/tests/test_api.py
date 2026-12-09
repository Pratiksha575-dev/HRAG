"""Integration tests against a real PostgreSQL.

Two ways to provide one:
  1. Set HRAG_TEST_DATABASE_URL to a SCRATCH database whose name ends in "_test"
     (it is wiped at the start of every run), e.g.
       postgresql://postgres:PASSWORD@localhost:5432/hrag_test
  2. Or install `pgserver` (Linux/macOS) for a throw-away server.
If neither is available this module is skipped.
"""
import unittest

try:
    from dbsetup import PW  # noqa: F401  (must come first: prepares the scratch DB)
except ImportError:      # run as `unittest tests.test_api`
    from tests.dbsetup import PW  # noqa: F401

from fastapi.testclient import TestClient  # noqa: E402

from app import cli, db  # noqa: E402
from app.main import create_app  # noqa: E402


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
        self.user("pwuser", "employee", dept=self.dAh["id"])
        t = self.login("pwuser")
        r = self.post(t, "/auth/change-password", {"old_password": "wrong-old", "new_password": "NewPassw0rd!"})
        self.assertEqual(r.status_code, 400)
        r = self.post(t, "/auth/change-password", {"old_password": PW, "new_password": PW})
        self.assertEqual(r.status_code, 400)                     # must be a different one
        r = self.post(t, "/auth/change-password", {"old_password": PW, "new_password": "NewPassw0rd!"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.get(t, "/auth/me").status_code, 401)             # earlier sign-ins end
        self.assertEqual(self.get(r.json()["access_token"], "/auth/me").status_code, 200)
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
    def test_only_headquarters_creates_accounts(self):
        body = {"username": "nope1", "password": PW, "role": "employee", "dept_id": self.dAh["id"]}
        for who in ("dirA", "hodAh", "empAh"):
            self.assertEqual(self.post(self.tok[who], "/org/users", body).status_code, 403, who)

    def test_who_may_ask_for_which_account(self):
        ask = lambda who, **kw: self.post(self.tok[who], "/account-requests", {"full_name": "New Person", **kw}).status_code
        self.assertEqual(ask("dirA", role="employee", dept_id=self.dAe["id"]), 201)
        self.assertEqual(ask("dirA", role="employee", dept_id=self.dBh["id"]), 403)      # another unit
        self.assertEqual(ask("dirA", role="director", branch_id=self.bA["id"]), 403)     # only below the own unit
        self.assertEqual(ask("hodAh", role="employee", dept_id=self.dAh["id"]), 201)
        self.assertEqual(ask("hodAh", role="hod", dept_id=self.dAh["id"]), 403)
        self.assertEqual(ask("hodAh", role="employee", dept_id=self.dAe["id"]), 403)
        self.assertEqual(ask("empAh", role="employee", dept_id=self.dAh["id"]), 403)
        self.assertEqual(ask("hodAh", role="hq"), 422)

    def test_request_approval_temporary_password_and_first_sign_in(self):
        made = self.post(self.tok["hodAh"], "/account-requests",
                         {"full_name": "Asha Verma", "designation": "Scientist", "role": "employee",
                          "dept_id": self.dAh["id"], "username": "asha"})
        self.assertEqual(made.status_code, 201)
        rid = made.json()["id"]
        approve = {"username": "asha.verma", "password": "Temp-pass-1"}
        for who in ("hodAh", "dirA"):                                   # deciding is for headquarters
            self.assertEqual(self.post(self.tok[who], f"/account-requests/{rid}/approve", approve).status_code, 403)
        done = self.post(self.hq, f"/account-requests/{rid}/approve", approve)
        self.assertEqual(done.status_code, 200, done.text)
        self.assertEqual(self.post(self.hq, f"/account-requests/{rid}/approve", approve).status_code, 409)
        mine = next(x for x in self.get(self.tok["hodAh"], "/account-requests").json() if x["id"] == rid)
        self.assertEqual((mine["status"], mine["created_username"]), ("approved", "asha.verma"))
        self.assertNotIn("Temp-pass-1", str(mine))                       # the requester never gets the password
        self.assertEqual(self.get(self.tok["dirA"], "/account-requests").json().count(mine), 0)

        login = self.c.post("/auth/login", json={"username": "asha.verma", "password": "Temp-pass-1"}).json()
        self.assertTrue(login["user"]["must_change_password"])
        temp = login["access_token"]
        self.assertEqual(self.get(temp, "/auth/me").status_code, 200)
        for path in ("/documents", "/chat/sessions", "/org/tree", "/projects"):    # nothing else until changed
            self.assertEqual(self.get(temp, path).status_code, 403, path)
        self.assertEqual(self.post(temp, "/chat", {"message": "hello"}).status_code, 403)
        changed = self.post(temp, "/auth/change-password", {"old_password": "Temp-pass-1", "new_password": "My-own-pass-9"})
        self.assertEqual(changed.status_code, 200)
        self.assertFalse(changed.json()["user"]["must_change_password"])
        self.assertEqual(self.get(changed.json()["access_token"], "/documents").status_code, 200)

    def test_waiting_account_requests_are_counted_for_headquarters_only(self):
        count = lambda tok: self.get(tok, "/notifications").json()
        before = count(self.hq)["accounts"]
        rid = self.post(self.tok["hodAh"], "/account-requests",
                        {"full_name": "Counted Person", "role": "employee", "dept_id": self.dAh["id"]}).json()["id"]
        self.assertEqual(count(self.hq)["accounts"], before + 1)
        self.assertEqual(count(self.hq)["total"], count(self.hq)["inbox"] + count(self.hq)["mine"]
                         + count(self.hq)["grants"] + count(self.hq)["cowork"])      # the bell total is unchanged
        for who in ("dirA", "hodAh", "empAh"):
            self.assertEqual(count(self.tok[who])["accounts"], 0, who)
        self.post(self.hq, f"/account-requests/{rid}/reject", {"note": "test"})
        self.assertEqual(count(self.hq)["accounts"], before)

    def test_request_rejection(self):
        rid = self.post(self.tok["dirA"], "/account-requests",
                        {"full_name": "No Thanks", "role": "employee", "dept_id": self.dAh["id"]}).json()["id"]
        r = self.post(self.hq, f"/account-requests/{rid}/reject", {"note": "No vacancy"})
        self.assertEqual((r.status_code, r.json()["status"], r.json()["decision_note"]), (200, "rejected", "No vacancy"))

    def test_only_headquarters_changes_sign_in_names_and_passwords(self):
        u = self.user("resetme", "employee", dept=self.dAh["id"])
        old = self.login("resetme")
        patch = lambda tok, body: self.c.patch(f"/org/users/{u['id']}", json=body, headers={"Authorization": f"Bearer {tok}"})
        for body in ({"username": "other"}, {"new_password": "Another-pass-2"}):
            self.assertEqual(patch(self.tok["hodAh"], body).status_code, 403)
            self.assertEqual(patch(self.tok["dirA"], body).status_code, 403)
        self.assertEqual(patch(self.tok["hodAh"], {"full_name": "Fine To Edit"}).status_code, 200)
        self.assertEqual(patch(self.hq, {"new_password": "Another-pass-2", "require_change": True}).status_code, 200)
        self.assertEqual(self.get(old, "/auth/me").status_code, 401)        # the old sign-in ends with the reset
        self.assertTrue(self.get(self.login("resetme", "Another-pass-2"), "/auth/me").json()["must_change_password"])

    def test_command_line_password_recovery(self):
        self.user("forgot", "employee", dept=self.dAh["id"])
        old = self.login("forgot")
        with db.connection() as conn:
            self.assertTrue(cli.reset_password(conn, "forgot", "Recovered-pass-3"))
            self.assertFalse(cli.reset_password(conn, "nobody-here", "Recovered-pass-3"))
            listed = cli.list_users(conn)
        self.assertEqual(self.get(old, "/auth/me").status_code, 401)
        self.login("forgot", "Recovered-pass-3")
        self.assertIn("forgot", [x["username"] for x in listed])
        self.assertNotIn("password_hash", listed[0])

    def test_one_hod_per_department_and_duplicate_username(self):
        r = self.post(self.hq, "/org/users",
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
        u = self.user("victim", "employee", dept=self.dAh["id"])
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
