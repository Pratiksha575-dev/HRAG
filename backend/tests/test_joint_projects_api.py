"""Joint projects (ask and give access per project) and the notification counts, verified end to end through /chat."""
import io
import unittest

try:
    from dbsetup import PW
except ImportError:
    from tests.dbsetup import PW

from fastapi.testclient import TestClient  # noqa: E402

from app import cli, db  # noqa: E402
from app.main import create_app  # noqa: E402

Q_GLACIER = "Glacier core isotope drilling log"
Q_MORAINE = "Moraine boulder survey fieldbook"


class JointProjectApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = TestClient(create_app())
        cls.c = cls.ctx.__enter__()
        with db.connection() as conn:
            cli.bootstrap_hq(conn, "hq", PW)
        cls.tok = {"hq": cls.login("hq")}
        a = cls.ok("hq", "/org/branches", {"name": "Joint Lab North"})
        b = cls.ok("hq", "/org/branches", {"name": "Joint Lab South"})
        cls.a1 = cls.ok("hq", "/org/departments", {"branch_id": a["id"], "name": "JP Ice"})
        cls.b1 = cls.ok("hq", "/org/departments", {"branch_id": b["id"], "name": "JP Rock"})
        cls.b2 = cls.ok("hq", "/org/departments", {"branch_id": b["id"], "name": "JP Sand"})
        for name, role, dept in (("jp_hod_a", "hod", cls.a1), ("jp_hod_b", "hod", cls.b1), ("jp_emp_b", "employee", cls.b1),
                                 ("jp_emp_x", "employee", cls.b2)):
            cls.ok("hq", "/org/users", {"username": name, "password": PW, "role": role, "dept_id": dept["id"]})
            cls.tok[name] = cls.login(name)
        cls.ok("hq", "/org/users", {"username": "jp_dir_b", "password": PW, "role": "director", "branch_id": b["id"]})
        cls.tok["jp_dir_b"] = cls.login("jp_dir_b")
        cls.joint = cls.ok("jp_hod_a", "/projects", {"name": "JP Joint Drilling", "owner_dept_id": cls.a1["id"],
                                                     "participant_dept_ids": [cls.b1["id"]]})
        invite = cls.c.get("/cowork/requests", headers=cls.h("jp_hod_b")).json()
        invite = next(x for x in invite if x["project_id"] == cls.joint["id"])
        cls.ok("jp_hod_b", f"/cowork/requests/{invite['id']}/decide", {"accept": True})
        cls.solo = cls.ok("jp_hod_a", "/projects", {"name": "JP Solo Study", "owner_dept_id": cls.a1["id"]})
        for text, name, project in ((f"{Q_GLACIER} for the north shelf.", "glacier.txt", cls.joint["id"]),
                                    (f"{Q_MORAINE} of the valley.", "moraine.txt", cls.solo["id"])):
            r = cls.c.post("/documents", data={"dept_id": cls.a1["id"], "project_id": project, "default_level": "internal"},
                           files={"file": (name, io.BytesIO(text.encode()))}, headers=cls.h("jp_hod_a"))
            assert r.status_code == 201, r.text

    @classmethod
    def tearDownClass(cls):
        cls.ctx.__exit__(None, None, None)

    @classmethod
    def login(cls, u):
        r = cls.c.post("/auth/login", json={"username": u, "password": PW})
        assert r.status_code == 200, r.text
        return r.json()["access_token"]

    @classmethod
    def h(cls, who):
        return {"Authorization": f"Bearer {cls.tok[who]}"}

    @classmethod
    def ok(cls, who, path, body):
        r = cls.c.post(path, json=body, headers=cls.h(who))
        assert r.status_code < 300, (path, r.text)
        return r.json()

    def call(self, who, method, path, body=None):
        return self.c.request(method, path, json=body, headers=self.h(who))

    def get(self, who, path):
        r = self.call(who, "GET", path)
        self.assertEqual(r.status_code, 200, (path, r.text))
        return r.json()

    def status(self, who, question):
        return self.ok(who, "/chat", {"message": question})["status"]

    def news(self, who):
        return self.get(who, "/notifications")

    def seen(self, who, box):
        self.ok(who, "/notifications/seen", {"box": box})

    def ask_for(self, who, project, dept, reason="Needed for the joint field season"):
        return self.call(who, "POST", "/access-requests/project",
                         {"project_id": project["id"], "dept_id": dept["id"], "reason": reason})

    def joint_for(self, who):
        return {p["name"]: p for p in self.get(who, "/joint-projects") if p["name"].startswith("JP ")}

    def test_only_people_on_a_joint_project_see_it_or_may_ask(self):
        self.assertEqual(list(self.joint_for("jp_emp_b")), ["JP Joint Drilling"])       # the solo project is not joint
        self.assertEqual(self.joint_for("jp_emp_x"), {})
        self.assertEqual(self.get("hq", "/joint-projects"), [])
        self.assertEqual(self.ask_for("jp_emp_x", self.joint, self.a1).status_code, 404)    # not their project
        self.assertEqual(self.ask_for("jp_emp_b", self.solo, self.a1).status_code, 404)
        self.assertEqual(self.ask_for("jp_emp_b", self.joint, self.b2).status_code, 404)    # not on that project
        self.assertEqual(self.ask_for("jp_emp_b", self.joint, self.b1).status_code, 400)    # their own department
        self.assertEqual(self.ask_for("jp_dir_b", self.joint, self.b1).status_code, 400)    # a department they head
        self.assertEqual(self.c.get("/joint-projects").status_code, 401)
        self.assertEqual(self.c.get("/notifications").status_code, 401)

    def test_request_decide_notify_and_revoke(self):
        self.seen("jp_emp_b", "grants")
        self.assertEqual(self.status("jp_emp_b", Q_GLACIER), "restricted")
        before = self.news("jp_hod_a")["inbox"]
        r = self.ask_for("jp_emp_b", self.joint, self.a1)
        self.assertEqual(r.status_code, 201, r.text)
        rid = r.json()["id"]
        self.assertEqual(r.json()["project"], "JP Joint Drilling")
        self.assertEqual(self.ask_for("jp_emp_b", self.joint, self.a1).json()["id"], rid)   # not asked twice
        self.assertEqual(self.news("jp_hod_a")["inbox"], before + 1)
        self.assertEqual(self.news("jp_emp_x")["total"], 0)
        waiting = {x["id"]: x for x in self.get("jp_hod_a", "/access-requests?box=inbox")}[rid]
        self.assertEqual((waiting["project"], waiting["question"]), ("JP Joint Drilling", "Needed for the joint field season"))
        view = self.joint_for("jp_emp_b")["JP Joint Drilling"]["departments"]
        self.assertEqual([(d["owner"], d["yours"], d["requested"], d["granted_level"]) for d in view],
                         [(True, False, True, None), (False, True, False, None)])

        # approval can never reach beyond the project that was asked for
        wider = self.call("jp_hod_a", "POST", f"/access-requests/{rid}/decide",
                          {"approve": True, "project_id": self.solo["id"]})
        self.assertEqual(wider.status_code, 400, wider.text)
        done = self.ok("jp_hod_a", f"/access-requests/{rid}/decide", {"approve": True, "max_level": "internal"})
        self.assertEqual(self.status("jp_emp_b", Q_GLACIER), "answered")
        self.assertNotEqual(self.status("jp_emp_b", Q_MORAINE), "answered")
        self.assertEqual(self.news("jp_hod_a")["inbox"], before)
        mine = self.news("jp_emp_b")
        self.assertEqual((mine["mine"], mine["grants"]), (1, 0))          # one piece of news, not two
        self.seen("jp_emp_b", "mine")
        self.assertEqual(self.news("jp_emp_b")["mine"], 0)
        view = self.joint_for("jp_emp_b")["JP Joint Drilling"]["departments"][0]
        self.assertEqual((view["granted_level"], view["requested"]), ("internal", False))

        grant = next(g for g in self.get("jp_emp_b", "/grants/received") if g["project"] == "JP Joint Drilling")
        self.assertEqual(grant["status"], "active")
        shared = self.joint_for("jp_hod_a")["JP Joint Drilling"]["shared"]
        self.assertIn(grant["id"], [g["grant_id"] for g in shared])
        self.seen("jp_emp_b", "grants")
        self.ok("jp_hod_a", f"/grants/{grant['id']}/revoke", None)
        self.assertEqual(self.news("jp_emp_b")["grants"], 1)              # the person is told it has gone
        self.assertEqual(self.status("jp_emp_b", Q_GLACIER), "restricted")
        self.assertEqual(next(g for g in self.get("jp_emp_b", "/grants/received") if g["id"] == grant["id"])["status"],
                         "revoked")
        self.seen("jp_emp_b", "grants")
        self.assertEqual(self.news("jp_emp_b")["grants"], 0)
        self.assertEqual(done["status"], "approved")

    def test_a_new_grant_is_announced_to_those_who_receive_it_not_to_its_maker(self):
        for who in ("jp_hod_a", "jp_hod_b", "jp_emp_x"):
            self.seen(who, "grants")
        g = self.ok("jp_hod_a", "/grants", {"grantor_dept_id": self.a1["id"], "grantee_type": "dept",
                                            "grantee_id": self.b1["id"], "project_id": self.joint["id"],
                                            "max_level": "internal"})
        try:
            self.assertEqual(self.news("jp_hod_b")["grants"], 1)
            self.assertEqual(self.news("jp_hod_a")["grants"], 0)
            self.assertEqual(self.news("jp_emp_x")["grants"], 0)          # another department hears nothing
            self.assertNotIn(g["id"], [x["id"] for x in self.get("jp_emp_x", "/grants/received")])
        finally:
            self.ok("jp_hod_a", f"/grants/{g['id']}/revoke", None)


if __name__ == "__main__":
    unittest.main()
