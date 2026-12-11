"""The layered organisation end to end through the API: clusters, partner sharing, project teams, the new levels,
person and cluster grants, editing names, Internal Audit, and emptying the data (fake embedder + fake LLM)."""
import base64
import json
import unittest

try:
    from dbsetup import PW
except ImportError:
    from tests.dbsetup import PW

from fastapi.testclient import TestClient  # noqa: E402

from app import cli, db  # noqa: E402
from app.main import create_app  # noqa: E402

SHARED = ("Nimbus electrode joint test results show four hundred stable charge cycles.\n\n"
          "[[CONFIDENTIAL]]Nimbus electrode supplier price is SECRETCOST-9141 per kilogram.[[/CONFIDENTIAL]]")
PRIVATE = "Quillon electrode internal notebook PRIVATE-7713 records the owner team observations only."
CONF = "Vantor electrode patent draft PIONLY-5528 is kept for the principal investigator and management."
CLUSTER_DOC = "Tessaly shared furnace booking guide CLUSTERNOTE-31 for every researcher of the materials cluster."
LAB_DOC = "Orrery cleanroom entry procedure LABNOTE-47 for the nanotechnology laboratory."


class NiartApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = TestClient(create_app())
        cls.c = cls.ctx.__enter__()
        with db.connection() as conn:
            cli.bootstrap_hq(conn, "hq", PW)
        cls.tok = {"hq": cls.login("hq")}
        unit = lambda name, kind, parent=None: cls.must(201, "post", "hq", "/org/branches",
                                                        {"name": name, "kind": kind, "parent_id": parent})
        cls.root = unit("NT Headquarters", "headquarters")
        cls.materials = unit("NT Materials Cluster", "cluster", cls.root["id"])
        cls.energy = unit("NT Energy Cluster", "cluster", cls.root["id"])
        cls.metals = unit("NT Metals Lab", "laboratory", cls.materials["id"])
        cls.nano = unit("NT Nano Lab", "laboratory", cls.materials["id"])
        cls.storage = unit("NT Storage Lab", "laboratory", cls.energy["id"])
        dept = lambda parent, name, **kw: cls.must(201, "post", "hq", "/org/departments",
                                                   {"branch_id": parent["id"], "name": name, **kw})
        cls.dAlloy = dept(cls.metals, "NT Alloys")
        cls.dNano = dept(cls.nano, "NT Nanosynthesis")
        cls.dBatt = dept(cls.storage, "NT Batteries")
        cls.dHr = dept(cls.root, "NT Human Resources")
        cls.dAudit = dept(cls.root, "NT Internal Audit", audit_wide=True)
        cls.ids = {}
        for name, role, where in (
                ("nt_dg_mat", "director", {"branch_id": cls.materials["id"]}),
                ("nt_dir_nano", "director", {"branch_id": cls.nano["id"]}),
                ("nt_hod_nano", "hod", {"dept_id": cls.dNano["id"]}),
                ("nt_hod_batt", "hod", {"dept_id": cls.dBatt["id"]}),
                ("nt_pi_batt", "employee", {"dept_id": cls.dBatt["id"]}),
                ("nt_emp_batt", "employee", {"dept_id": cls.dBatt["id"]}),
                ("nt_member_nano", "employee", {"dept_id": cls.dNano["id"]}),
                ("nt_emp_nano", "employee", {"dept_id": cls.dNano["id"]}),
                ("nt_emp_alloy", "employee", {"dept_id": cls.dAlloy["id"]}),
                ("nt_emp_hr", "employee", {"dept_id": cls.dHr["id"]}),
                ("nt_emp_audit", "employee", {"dept_id": cls.dAudit["id"]})):
            u = cls.must(201, "post", "hq", "/org/users",
                         {"username": name, "password": PW, "role": role, "full_name": name.title(), **where})
            cls.ids[name] = u["id"]
            cls.tok[name] = cls.login(name)
        cls.project = cls.must(201, "post", "nt_hod_batt", "/projects",
                               {"name": "NT Joint Electrode", "owner_dept_id": cls.dBatt["id"],
                                "participant_dept_ids": [cls.dNano["id"]]})
        pid = cls.project["id"]
        invite = next(x for x in cls.must(200, "get", "nt_hod_nano", "/cowork/requests") if x["project_id"] == pid)
        cls.must(200, "post", "nt_hod_nano", f"/cowork/requests/{invite['id']}/decide", {"accept": True})
        cls.must(201, "post", "nt_hod_batt", f"/projects/{pid}/members", {"user_id": cls.ids["nt_pi_batt"], "role": "pi"})
        cls.must(201, "post", "nt_hod_nano", f"/projects/{pid}/members", {"user_id": cls.ids["nt_member_nano"]})
        cls.shared = cls.upload("nt_hod_batt", cls.dBatt, "shared.txt", SHARED, project_id=pid, partner_shared="true")
        cls.private = cls.upload("nt_hod_batt", cls.dBatt, "private.txt", PRIVATE, project_id=pid)
        cls.conf = cls.upload("nt_hod_batt", cls.dBatt, "conf.txt", CONF, project_id=pid, default_level="confidential")
        cls.cluster = cls.upload("nt_hod_nano", cls.dNano, "cluster.txt", CLUSTER_DOC, default_level="cluster")
        cls.lab = cls.upload("nt_hod_nano", cls.dNano, "lab.txt", LAB_DOC, default_level="lab")

    @classmethod
    def tearDownClass(cls):
        cls.ctx.__exit__(None, None, None)

    # ------------------------------------------------------------ helpers
    @classmethod
    def login(cls, u):
        return cls.c.post("/auth/login", json={"username": u, "password": PW}).json()["access_token"]

    @classmethod
    def h(cls, who):
        return {"Authorization": f"Bearer {cls.tok[who]}"}

    @classmethod
    def must(cls, status, method, who, path, body=None):
        r = cls.c.request(method.upper(), path, json=body, headers=cls.h(who))
        assert r.status_code == status, f"{method} {path} as {who}: {r.status_code} {r.text}"
        return r.json() if r.content else None

    @classmethod
    def upload(cls, who, dept, filename, text, **form):
        r = cls.c.post("/documents", files={"file": (filename, text.encode(), "text/plain")},
                       data={"dept_id": dept["id"], **form}, headers=cls.h(who))
        assert r.status_code == 201, r.text
        return r.json()["id"]

    def view(self, who, doc):
        r = self.c.get(f"/documents/{doc}/view", headers=self.h(who))
        return r.status_code, json.dumps(r.json())

    def sees(self, who, doc, needle):
        code, body = self.view(who, doc)
        return code == 200 and needle in body

    # ------------------------------------------------------------ partner sharing
    def test_partner_team_and_head_read_the_shared_document_without_a_request(self):
        for who in ("nt_member_nano", "nt_hod_nano", "nt_dg_mat"):
            code, body = self.view(who, self.shared)
            self.assertEqual(code, 200, who)
            self.assertIn("four hundred stable", body)
            self.assertNotIn("SECRETCOST", body, who)          # a higher-marked paragraph is never shared

    def test_unshared_documents_and_outsiders_stay_out(self):
        for who in ("nt_member_nano", "nt_hod_nano"):
            self.assertEqual(self.view(who, self.private)[0], 404, who)
            self.assertEqual(self.view(who, self.conf)[0], 404, who)
        for who in ("nt_emp_nano", "nt_emp_alloy", "nt_emp_hr"):
            self.assertEqual(self.view(who, self.shared)[0], 404, who)

    def test_partner_sharing_answers_in_chat_and_never_leaks(self):
        r = self.must(200, "post", "nt_member_nano", "/chat", {"message": "Nimbus electrode joint test results cycles"})
        self.assertIn("shared.txt", [c["filename"] for c in r["citations"]])
        self.assertNotIn("SECRETCOST", json.dumps(r))
        r = self.must(200, "post", "nt_emp_nano", "/chat", {"message": "Nimbus electrode joint test results cycles"})
        self.assertEqual(r["status"], "restricted")

    def test_partner_shared_listing(self):
        names = {d["filename"] for d in self.must(200, "get", "nt_member_nano", "/documents")}
        self.assertIn("shared.txt", names)
        self.assertFalse({"private.txt", "conf.txt"} & names)

    def test_unticking_and_ticking_sharing_takes_effect_at_once(self):
        self.must(200, "patch", "nt_hod_batt", f"/documents/{self.shared}/sharing", {"partner_shared": False})
        try:
            self.assertEqual(self.view("nt_member_nano", self.shared)[0], 404)
        finally:
            self.must(200, "patch", "nt_hod_batt", f"/documents/{self.shared}/sharing", {"partner_shared": True})
        self.assertEqual(self.view("nt_member_nano", self.shared)[0], 200)
        self.must(404, "patch", "nt_member_nano", f"/documents/{self.shared}/sharing", {"partner_shared": False})

    def test_department_restricted_cannot_be_shared(self):
        r = self.c.post("/documents", files={"file": ("x.txt", b"Some restricted staffing text here.", "text/plain")},
                        data={"dept_id": self.dBatt["id"], "project_id": self.project["id"], "shareable": "false",
                              "partner_shared": "true"}, headers=self.h("nt_hod_batt"))
        self.assertEqual(r.status_code, 400, r.text)

    # ------------------------------------------------------------ Principal Investigator and levels
    def test_principal_investigator_reads_confidential_of_the_project(self):
        self.assertTrue(self.sees("nt_pi_batt", self.conf, "PIONLY-5528"))
        self.assertEqual(self.view("nt_emp_batt", self.conf)[0], 404)

    def test_cluster_and_laboratory_levels(self):
        self.assertTrue(self.sees("nt_emp_alloy", self.cluster, "CLUSTERNOTE"))      # same cluster, other lab
        self.assertEqual(self.view("nt_emp_batt", self.cluster)[0], 404)             # other cluster
        self.assertTrue(self.sees("nt_emp_nano", self.lab, "LABNOTE"))
        self.assertEqual(self.view("nt_emp_alloy", self.lab)[0], 404)                # same cluster, other lab
        self.assertEqual(self.view("nt_emp_hr", self.cluster)[0], 404)

    def test_cluster_director_manages_only_that_cluster(self):
        tree = {u["name"] for u in self.must(200, "get", "nt_dg_mat", "/org/tree")}
        self.assertEqual(tree, {"NT Materials Cluster", "NT Metals Lab", "NT Nano Lab"})
        self.assertTrue(self.sees("nt_dg_mat", self.lab, "LABNOTE"))
        self.assertEqual(self.view("nt_dg_mat", self.private)[0], 404)
        self.must(403, "patch", "nt_dg_mat", f"/org/branches/{self.storage['id']}", {"name": "Taken Over Lab"})
        self.must(403, "post", "nt_dir_nano", "/org/branches", {"name": "NT Rogue Lab", "parent_id": self.materials["id"]})

    # ------------------------------------------------------------ grants
    def test_person_grant_then_revoke(self):
        g = self.must(201, "post", "nt_hod_batt", "/grants",
                      {"grantor_dept_id": self.dBatt["id"], "grantee_type": "user",
                       "grantee_id": self.ids["nt_emp_alloy"], "project_id": self.project["id"]})
        self.assertTrue(self.sees("nt_emp_alloy", self.private, "PRIVATE-7713"))
        self.assertEqual(self.view("nt_emp_nano", self.private)[0], 404)             # only that one person
        self.must(200, "post", "nt_hod_batt", f"/grants/{g['id']}/revoke")
        self.assertEqual(self.view("nt_emp_alloy", self.private)[0], 404)

    def test_principal_investigator_may_share_own_project_up_to_department_level(self):
        body = {"grantor_dept_id": self.dBatt["id"], "grantee_type": "user", "grantee_id": self.ids["nt_emp_hr"],
                "project_id": self.project["id"], "max_level": "confidential"}
        self.must(403, "post", "nt_pi_batt", "/grants", body)
        self.must(403, "post", "nt_emp_batt", "/grants", {**body, "max_level": "internal"})
        g = self.must(201, "post", "nt_pi_batt", "/grants", {**body, "max_level": "internal"})
        self.assertTrue(self.sees("nt_emp_hr", self.private, "PRIVATE-7713"))
        self.assertEqual(self.view("nt_emp_hr", self.conf)[0], 404)
        self.must(200, "post", "nt_pi_batt", f"/grants/{g['id']}/revoke")

    def test_cluster_grant_reaches_every_laboratory_in_it(self):
        g = self.must(201, "post", "nt_hod_batt", "/grants",
                      {"grantor_dept_id": self.dBatt["id"], "grantee_type": "branch",
                       "grantee_id": self.materials["id"], "project_id": self.project["id"]})
        for who in ("nt_emp_alloy", "nt_emp_nano"):
            self.assertTrue(self.sees(who, self.private, "PRIVATE-7713"), who)
        self.assertEqual(self.view("nt_emp_hr", self.private)[0], 404)
        self.must(200, "post", "nt_hod_batt", f"/grants/{g['id']}/revoke")

    # ------------------------------------------------------------ editing: nothing is fixed
    def test_names_and_titles_are_editable(self):
        self.must(200, "patch", "hq", f"/org/branches/{self.metals['id']}", {"name": "NT Metallurgy Lab", "code": "NML"})
        self.must(200, "patch", "nt_hod_batt", f"/org/departments/{self.dBatt['id']}", {"name": "NT Battery Technology"})
        u = self.must(200, "patch", "hq", f"/org/users/{self.ids['nt_emp_hr']}",
                      {"full_name": "Renamed Person", "designation": "HR Officer"})
        self.assertEqual((u["full_name"], u["designation"]), ("Renamed Person", "HR Officer"))
        mine = self.must(200, "patch", "nt_hod_nano", f"/org/users/{self.ids['nt_hod_nano']}", {"full_name": "My Own Name"})
        self.assertEqual(mine["full_name"], "My Own Name")                    # anyone who manages may fix own name
        self.must(403, "patch", "nt_hod_nano", f"/org/users/{self.ids['nt_hod_nano']}", {"is_active": False})
        self.must(200, "patch", "hq", f"/projects/{self.project['id']}", {"name": "NT Joint Electrode Programme"})
        r = self.c.get("/org/profile")                                    # shown on the sign-in screen
        self.assertEqual(r.status_code, 200)
        p = self.must(200, "patch", "hq", "/org/profile", {"org_name": "Any Institute", "role_hod": "Group Head"})
        self.assertEqual((p["org_name"], p["role_hod"]), ("Any Institute", "Group Head"))
        self.must(422, "patch", "hq", "/org/profile", {"nonsense": "x"})
        self.must(403, "patch", "nt_hod_batt", "/org/profile", {"org_name": "Nope"})
        reset = self.must(200, "patch", "hq", "/org/profile", {"org_name": "", "role_hod": ""})
        self.assertEqual(reset["role_hod"], "Department Head")

    def test_emblem_upload_is_headquarters_only_and_checked(self):
        magic = bytes.fromhex("89504e470d0a1a0a")                          # the PNG file signature
        uri = lambda raw: "data:image/png;base64," + base64.b64encode(raw).decode()
        png = uri(magic + b"0" * 40)
        self.must(403, "put", "nt_dg_mat", "/org/emblem", {"image": png})
        for bad in ("data:image/svg+xml;base64,PHN2Zz4=", uri(b"<script>"), "data:image/png;base64,***",
                    "https://example.org/logo.png", uri(magic + b"0" * 210_000)):
            self.must(422, "put", "hq", "/org/emblem", {"image": bad})
        self.must(204, "put", "hq", "/org/emblem", {"image": png})
        self.assertEqual(self.c.get("/org/profile").json()["org_emblem"], png)     # public: shown at sign-in
        self.must(204, "delete", "hq", "/org/emblem")
        self.assertEqual(self.c.get("/org/profile").json()["org_emblem"], "")

    def test_units_and_departments_in_use_cannot_be_deleted(self):
        self.must(409, "delete", "hq", f"/org/branches/{self.materials['id']}")
        self.must(409, "delete", "hq", f"/org/departments/{self.dNano['id']}")
        spare = self.must(201, "post", "hq", "/org/departments", {"branch_id": self.nano["id"], "name": "NT Spare"})
        self.must(204, "delete", "hq", f"/org/departments/{spare['id']}")

    # ------------------------------------------------------------ audit
    def test_internal_audit_sees_the_whole_log_other_staff_do_not(self):
        users = {e["username"] for e in self.must(200, "get", "nt_emp_audit", "/audit?limit=500")}
        self.assertIn("nt_hod_batt", users)
        self.must(403, "get", "nt_emp_hr", "/audit")
        mat = {e["username"] for e in self.must(200, "get", "nt_dg_mat", "/audit?limit=500")} - {None}
        self.assertNotIn("nt_hod_batt", mat)

    # ------------------------------------------------------------ runs last (names sort last)
    def test_zz1_removing_a_partner_ends_access(self):
        self.must(204, "delete", "nt_hod_batt", f"/projects/{self.project['id']}/partners/{self.dNano['id']}")
        for who in ("nt_member_nano", "nt_hod_nano"):
            self.assertEqual(self.view(who, self.shared)[0], 404, who)

    def test_zz2_empty_documents_then_everything(self):
        body = {"mode": "documents", "confirm": "yes", "password": PW}
        self.must(400, "post", "hq", "/admin/empty-data", body)
        body["confirm"] = "EMPTY DOCUMENTS"
        self.must(403, "post", "hq", "/admin/empty-data", {**body, "password": "wrong-password"})
        self.must(403, "post", "nt_dg_mat", "/admin/empty-data", body)
        out = self.must(200, "post", "hq", "/admin/empty-data", body)
        self.assertGreaterEqual(out["removed"]["documents"], 5)
        self.assertEqual(self.must(200, "get", "hq", "/documents"), [])
        self.assertTrue(self.must(200, "get", "hq", "/org/tree"))                    # organisation kept
        log = self.must(200, "get", "hq", "/audit")                                 # the log starts afresh
        self.assertEqual([e["action"] for e in log], ["empty_data"])
        self.must(200, "post", "hq", "/admin/empty-data",
                  {"mode": "everything", "confirm": "EMPTY EVERYTHING", "password": PW})
        self.assertEqual(self.must(200, "get", "hq", "/org/tree"), [])
        self.assertEqual({u["role"] for u in self.must(200, "get", "hq", "/org/users")}, {"hq"})
        unit = self.must(201, "post", "hq", "/org/branches", {"name": "Fresh Start Lab"})     # ready for new data
        self.must(201, "post", "hq", "/org/departments", {"branch_id": unit["id"], "name": "Fresh Department"})


if __name__ == "__main__":
    unittest.main()
