"""Replacing the organisation from inside the app: headquarters only, checked first, all-or-nothing, with one-time
passwords. Runs last (the module name sorts after the others) because it replaces everything in the scratch DB."""
import io
import json
import unittest
import zipfile

try:
    from dbsetup import PW
except ImportError:
    from tests.dbsetup import PW

from fastapi.testclient import TestClient  # noqa: E402

from app import cli, db, import_templates  # noqa: E402
from app.main import create_app  # noqa: E402

DOCS = ["docs/trial_report.txt", "docs/holiday_list.txt"]
STRUCTURE = {n: t for n, t in import_templates.FILES.items() if n.endswith(".csv")}


class OrganisationImportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = TestClient(create_app())
        cls.c = cls.ctx.__enter__()
        with db.connection() as conn:
            cli.bootstrap_hq(conn, "imp_admin", PW)
            cli.bootstrap_hq(conn, "imp_old_hq", PW)
        cls.admin = cls.token("imp_admin")
        b = cls.c.post("/org/branches", json={"name": "Old Demo Lab"}, headers=cls.admin).json()
        d = cls.c.post("/org/departments", json={"branch_id": b["id"], "name": "Old Demo Dept"}, headers=cls.admin).json()
        cls.c.post("/org/users", json={"username": "old_staff", "password": PW, "role": "employee", "dept_id": d["id"]},
                   headers=cls.admin)
        cls.c.post("/documents", files={"file": ("old.txt", b"Old demo document text about nothing.", "text/plain")},
                   data={"dept_id": d["id"]}, headers=cls.admin)

    @classmethod
    def tearDownClass(cls):
        cls.ctx.__exit__(None, None, None)

    @classmethod
    def token(cls, u, password=PW):
        r = cls.c.post("/auth/login", json={"username": u, "password": password})
        return {"Authorization": f"Bearer {r.json()['access_token']}"} if r.status_code == 200 else None

    def send(self, headers, files=None, **form):
        files = STRUCTURE if files is None else files
        return self.c.post("/admin/import-organisation", headers=headers,
                           files=[("files", (n, t.encode("utf-8-sig"), "text/csv")) for n, t in files.items()],
                           data={"document_paths": json.dumps(DOCS), **form})

    def count(self, table):
        with db.connection() as conn:
            return conn.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"]

    def test_1_only_headquarters_and_checking_changes_nothing(self):
        staff = self.token("old_staff")
        self.assertEqual(self.send(staff).status_code, 403)
        self.assertEqual(self.c.get("/admin/import-templates", headers=staff).status_code, 403)
        before = (self.count("branches"), self.count("users"), self.count("documents"))
        r = self.send(self.admin, mode="check").json()
        self.assertEqual((r["ok"], r["counts"]), (True, {"units": 3, "departments": 4, "people": 7, "projects": 1,
                                                         "grants": 1, "documents": 2}), r)
        broken = dict(STRUCTURE)
        broken["people.csv"] += "ghost,Ghost,,employee,nowhere,\n"
        r = self.send(self.admin, broken, mode="check").json()
        self.assertFalse(r["ok"])
        self.assertIn("unknown department 'nowhere'", " ".join(r["problems"]))
        r = self.c.post("/admin/import-organisation", headers=self.admin,
                        files=[("files", (n, t.encode(), "text/csv")) for n, t in STRUCTURE.items()],
                        data={"document_paths": "[]"}).json()
        self.assertIn("not found inside the folder", " ".join(r["problems"]))
        self.assertEqual((self.count("branches"), self.count("users"), self.count("documents")), before)

    def test_2_replacing_needs_the_phrase_and_password_and_a_broken_folder_deletes_nothing(self):
        before = self.count("users")
        self.assertEqual(self.send(self.admin, mode="apply", password=PW, confirm="yes").status_code, 400)
        self.assertEqual(self.send(self.admin, mode="apply", password="wrong-one", confirm="REPLACE ORGANISATION").status_code, 403)
        bad = dict(STRUCTURE)
        bad["names.csv"] = "setting,value\nnot_a_setting,x\n"
        r = self.send(self.admin, bad, mode="apply", password=PW, confirm="REPLACE ORGANISATION").json()
        self.assertFalse(r["ok"])
        self.assertEqual(self.count("users"), before)

    def test_3_the_templates_import_as_they_are_and_replace_everything(self):
        z = zipfile.ZipFile(io.BytesIO(self.c.get("/admin/import-templates", headers=self.admin).content))
        self.assertIn("organisation_import/people.csv", z.namelist())
        r = self.send(self.admin, mode="apply", password=PW, confirm="REPLACE ORGANISATION",
                      org_name="Imported Institute", org_short_name="II").json()
        self.assertTrue(r["ok"], r)
        self.assertEqual((r["created"]["departments"], r["created"]["people"]), (4, 7))
        self.assertEqual(self.count("documents"), 0)                       # old documents went with the old organisation
        names = json.dumps(self.c.get("/org/tree", headers=self.admin).json())
        self.assertIn("Alloys Department", names)
        self.assertNotIn("Old Demo", names)
        self.assertEqual(self.c.get("/org/profile").json()["org_name"], "Imported Institute")
        self.assertIsNone(self.token("old_staff"))
        self.assertIsNone(self.token("imp_old_hq"))                         # other old headquarters accounts too
        self.assertIsNotNone(self.token("imp_admin"))                       # never the person importing

        accounts = {a["username"]: a for a in r["accounts"]}
        self.assertEqual(len(accounts), 7)
        self.assertEqual(len({a["password"] for a in accounts.values()}), 7)       # one each
        first = self.token("head.alloys", accounts["head.alloys"]["password"])
        self.assertEqual(self.c.get("/documents", headers=first).status_code, 403)  # must choose own password first
        with db.connection() as conn:
            stored = json.dumps([dict(x) for x in conn.execute("SELECT detail FROM audit_log").fetchall()], default=str)
        self.assertNotIn(accounts["head.alloys"]["password"], stored)
        with db.connection() as conn:                                               # the old record went with the old organisation
            actions = [x["action"] for x in conn.execute("SELECT action FROM audit_log").fetchall()]
        self.assertEqual(actions.count("import_organisation"), 1)
        self.assertNotIn("user_create", actions)             # accounts made before the import left no trace

        plan = r["documents"]                                              # the app now uploads the files
        self.assertEqual([d["file"] for d in plan], DOCS)
        for d in plan:
            data = {k: str(d[k]) for k in ("dept_id", "default_level", "shareable", "partner_shared", "view_only")}
            if d["project_id"]:
                data["project_id"] = d["project_id"]
            up = self.c.post("/documents", files={"file": (d["file"].split("/")[-1],
                             import_templates.FILES[d["file"]].encode(), "text/plain")}, data=data, headers=self.admin)
            self.assertEqual(up.status_code, 201, up.text)
        self.assertEqual(self.count("documents"), 2)


if __name__ == "__main__":
    unittest.main()
