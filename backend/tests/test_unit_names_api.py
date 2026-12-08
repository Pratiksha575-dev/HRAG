"""Where access is asked for and given, a department is named with its laboratory AND its cluster."""
import unittest

try:
    from dbsetup import PW
except ImportError:
    from tests.dbsetup import PW

from fastapi.testclient import TestClient  # noqa: E402

from app import cli, db  # noqa: E402
from app.main import create_app  # noqa: E402


class UnitNameTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = TestClient(create_app())
        cls.c = cls.ctx.__enter__()
        with db.connection() as conn:
            cli.bootstrap_hq(conn, "hq", PW)
        cls.tok = {"hq": cls.login("hq")}
        cluster = cls.post("hq", "/org/branches", name="UN Cluster", kind="cluster")
        lab = cls.post("hq", "/org/branches", name="UN Lab", kind="laboratory", parent_id=cluster["id"])
        alone = cls.post("hq", "/org/branches", name="UN Lone Lab", kind="laboratory")
        cls.unit = lab["id"]
        cls.dept = {k: cls.post("hq", "/org/departments", branch_id=where["id"], name=name)["id"]
                    for k, where, name in (("a", lab, "UN Alpha"), ("b", alone, "UN Beta"))}
        for user, key in (("un_head_a", "a"), ("un_head_b", "b")):
            cls.post("hq", "/org/users", username=user, password=PW, role="hod", dept_id=cls.dept[key])
            cls.tok[user] = cls.login(user)
        cls.project = cls.post("hq", "/projects", name="UN Project", owner_dept_id=cls.dept["a"])["id"]

    @classmethod
    def tearDownClass(cls):
        cls.ctx.__exit__(None, None, None)

    @classmethod
    def login(cls, user):
        return cls.c.post("/auth/login", json={"username": user, "password": PW}).json()["access_token"]

    @classmethod
    def h(cls, who):
        return {"Authorization": f"Bearer {cls.tok[who]}"}

    @classmethod
    def post(cls, who, path, **body):
        r = cls.c.post(path, json=body, headers=cls.h(who))
        assert r.status_code < 300, (path, r.text)
        return r.json()

    def get(self, who, path):
        r = self.c.get(path, headers=self.h(who))
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    ALPHA = "UN Cluster / UN Lab / UN Alpha"
    BETA = "UN Lone Lab / UN Beta"                     # no cluster above it: nothing is made up

    def test_grants_co_working_and_joint_projects(self):
        given = self.post("un_head_a", "/grants", grantor_dept_id=self.dept["a"], grantee_type="dept",
                          grantee_id=self.dept["b"])
        self.assertEqual((given["grantor"], given["grantee"]), (self.ALPHA, self.BETA))
        whole = self.post("un_head_b", "/grants", grantor_dept_id=self.dept["b"], grantee_type="branch",
                          grantee_id=self.unit)
        self.assertEqual(whole["grantee"], "UN Cluster / UN Lab")
        invited = self.post("un_head_a", "/cowork/invite", project_id=self.project, dept_id=self.dept["b"])
        self.assertEqual((invited["owner"], invited["department"]), (self.ALPHA, self.BETA))
        self.post("un_head_b", f"/cowork/requests/{invited['id']}/decide", accept=True)
        mine = next(p for p in self.get("un_head_a", "/cowork/projects") if p["id"] == self.project)
        self.assertEqual((mine["owner"], [x["name"] for x in mine["partners"]]), (self.ALPHA, [self.BETA]))
        joint = next(p for p in self.get("un_head_b", "/joint-projects") if p["id"] == self.project)
        self.assertEqual({d["name"] for d in joint["departments"]}, {self.ALPHA, self.BETA})

    def test_access_requests_name_both_ends(self):
        made = self.post("un_head_b", "/cowork/invite", project_id=self.post(
            "un_head_b", "/projects", name="UN Second", owner_dept_id=self.dept["b"])["id"], dept_id=self.dept["a"])
        self.post("un_head_a", f"/cowork/requests/{made['id']}/decide", accept=True)
        asked = self.post("un_head_a", "/access-requests/project", project_id=made["project_id"],
                          dept_id=self.dept["b"])
        self.assertEqual(asked["target"], self.BETA)
        row = next(r for r in self.get("un_head_b", "/access-requests?box=inbox") if r["id"] == asked["id"])
        self.assertEqual((row["requester_branch"], row["requester_dept"]), ("UN Cluster / UN Lab", "UN Alpha"))


if __name__ == "__main__":
    unittest.main()
