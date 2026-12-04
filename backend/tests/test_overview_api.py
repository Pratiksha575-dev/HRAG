"""The organisation explorer and the home dashboard: they show no more than the caller could already see."""
import json
import unittest

try:
    from dbsetup import PW
except ImportError:
    from tests.dbsetup import PW

from fastapi.testclient import TestClient  # noqa: E402

from app import cli, db  # noqa: E402
from app.main import create_app  # noqa: E402


class OverviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = TestClient(create_app())
        cls.c = cls.ctx.__enter__()
        with db.connection() as conn:
            cli.bootstrap_hq(conn, "hq", PW)
        cls.tok = {"hq": cls.login("hq")}
        top = cls.post("hq", "/org/branches", {"name": "OV Cluster", "kind": "cluster"})
        cls.lab = cls.post("hq", "/org/branches", {"name": "OV Lab One", "parent_id": top["id"]})
        other = cls.post("hq", "/org/branches", {"name": "OV Lab Two", "parent_id": top["id"]})
        cls.d1 = cls.post("hq", "/org/departments", {"branch_id": cls.lab["id"], "name": "OV Optics"})
        cls.d2 = cls.post("hq", "/org/departments", {"branch_id": other["id"], "name": "OV Acoustics"})
        for name, role, where in (("ov_dir", "director", {"branch_id": cls.lab["id"]}),
                                  ("ov_hod", "hod", {"dept_id": cls.d1["id"]}),
                                  ("ov_emp", "employee", {"dept_id": cls.d1["id"]}),
                                  ("ov_hod2", "hod", {"dept_id": cls.d2["id"]})):
            cls.post("hq", "/org/users", {"username": name, "password": PW, "role": role, "full_name": name.upper(), **where})
            cls.tok[name] = cls.login(name)
        cls.post("ov_hod", "/projects", {"name": "OV Prism", "owner_dept_id": cls.d1["id"]})
        cls.post("ov_hod2", "/projects", {"name": "OV Echo", "owner_dept_id": cls.d2["id"]})
        for name, level in (("open.txt", "internal"), ("secret.txt", "confidential")):
            r = cls.c.post("/documents", files={"file": (name, b"Lens polishing notes for the optics bench.", "text/plain")},
                           data={"dept_id": cls.d1["id"], "default_level": level}, headers=cls.h("ov_hod"))
            assert r.status_code == 201, r.text
        for who in ("ov_emp", "ov_emp", "ov_hod2"):
            cls.post(who, "/chat", {"message": "lens polishing notes"})
        cls.post("ov_emp", "/chat", {"message": "hello"})

    @classmethod
    def tearDownClass(cls):
        cls.ctx.__exit__(None, None, None)

    @classmethod
    def login(cls, u):
        return cls.c.post("/auth/login", json={"username": u, "password": PW}).json()["access_token"]

    @classmethod
    def h(cls, who):
        return {"Authorization": f"Bearer {cls.tok[who]}"}

    @classmethod
    def post(cls, who, path, body):
        r = cls.c.post(path, json=body, headers=cls.h(who))
        assert r.status_code < 300, (path, r.text)
        return r.json()

    def get(self, who, path):
        r = self.c.get(path, headers=self.h(who))
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def test_explorer_follows_the_tree_each_role_may_see(self):
        for who, sees_other in (("hq", True), ("ov_dir", False), ("ov_hod", False), ("ov_emp", False)):
            text = json.dumps(self.get(who, "/org/explore"))
            self.assertIn("OV Optics", text, who)
            self.assertIn("OV Prism", text, who)
            self.assertEqual("OV Echo" in text, sees_other, who)
        self.assertEqual(self.c.get("/org/explore").status_code, 401)

    def test_directory_gives_managers_names_only(self):
        for who in ("hq", "ov_dir", "ov_hod"):
            units = self.get(who, "/org/directory")
            self.assertIn("OV Acoustics", json.dumps(units), who)             # to share with, or add as a partner
            for d in (d for u in units for d in u["departments"]):
                self.assertEqual(sorted(d), ["id", "name"], who)
            self.assertNotIn("OV Echo", json.dumps(units), who)
        self.assertEqual(self.c.get("/org/directory", headers=self.h("ov_emp")).status_code, 403)
        self.assertEqual(self.c.get("/org/directory").status_code, 401)

    def test_explorer_details_and_document_counts_only_for_managers(self):
        pick = lambda who: next(d for u in self.get(who, "/org/explore") for d in u["departments"] if d["name"] == "OV Optics")
        d = pick("ov_hod")
        self.assertEqual((d["heads"], d["people"], d["documents"]), (["OV_HOD"], 2, 2))
        self.assertIsNone(pick("ov_emp")["documents"])
        lab = next(u for u in self.get("ov_dir", "/org/explore") if u["name"] == "OV Lab One")
        self.assertEqual(lab["heads"], ["OV_DIR"])

    def test_dashboard_counts_follow_the_activity_log_rules(self):
        asked = lambda who: sum(x["questions"] for x in self.get(who, "/dashboard")["activity"])
        self.assertEqual(asked("ov_emp"), 3)                    # own, small talk included in the daily figure
        self.assertEqual(asked("ov_hod"), 3)                    # the department's people
        self.assertEqual(asked("ov_dir"), 3)                    # the unit
        self.assertEqual(asked("ov_hod2"), 1)                   # not the other department's
        self.assertGreaterEqual(asked("hq"), 4)
        mine = self.get("ov_emp", "/dashboard")
        self.assertEqual((mine["scope"], mine["totals"], len(mine["activity"])), ("own", None, 14))
        self.assertNotIn("smalltalk", [o["status"] for o in mine["outcomes"]])
        self.assertEqual(sum(x["count"] for x in mine["documents_by_level"]), 1)        # not the confidential one
        self.assertEqual({x["title"] for x in mine["recent"]}, {"lens polishing notes", "hello"})
        boss = self.get("ov_hod", "/dashboard")
        self.assertEqual(sum(x["count"] for x in boss["documents_by_level"]), 2)
        self.assertEqual(boss["totals"], {"departments": 1, "people": 2, "projects": 1})
        self.assertNotIn("lens polishing", json.dumps(boss))     # never other people's questions

    def test_dashboard_pending_actions(self):
        r = self.post("ov_hod2", "/chat", {"message": "lens polishing notes confidential optics bench"})
        if r["restricted"]:
            self.post("ov_hod2", "/access-requests", {"message_id": r["message_id"]})
            self.assertEqual(self.get("ov_hod", "/dashboard")["pending"]["access_requests"], 1)
            self.assertEqual(self.get("ov_hod2", "/dashboard")["pending"]["my_requests"], 1)
        self.post("ov_hod", "/account-requests", {"full_name": "New Optician", "role": "employee", "dept_id": self.d1["id"]})
        self.assertEqual(self.get("ov_hod", "/dashboard")["pending"]["account_requests"], 1)
        self.assertGreaterEqual(self.get("hq", "/dashboard")["pending"]["account_requests"], 1)
        self.assertEqual(self.get("ov_hod2", "/dashboard")["pending"]["account_requests"], 0)


if __name__ == "__main__":
    unittest.main()
