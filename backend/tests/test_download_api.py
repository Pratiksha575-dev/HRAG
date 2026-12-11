"""Downloading originals: only for someone who may read ALL of a file, respecting view-only, and always recorded."""
import unittest

try:
    from dbsetup import PW
except ImportError:
    from tests.dbsetup import PW

from fastapi.testclient import TestClient  # noqa: E402

from app import cli, db  # noqa: E402
from app.main import create_app  # noqa: E402

PLAIN = b"Kiln shift roster guidance for the whole glass team."
MIXED = b"Glass batch trial notes for the team.\n\n[[CONFIDENTIAL]]Frit supplier price DLSECRET-5150.[[/CONFIDENTIAL]]"
HIDDEN_BY_DEFAULT = b"[[PUBLIC]]Open day poster text for visitors.[[/PUBLIC]]"


class DownloadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = TestClient(create_app())
        cls.c = cls.ctx.__enter__()
        with db.connection() as conn:
            cli.bootstrap_hq(conn, "hq", PW)
        cls.tok = {"hq": cls.login("hq")}
        b = cls.post("hq", "/org/branches", {"name": "DL Lab"})
        cls.d = cls.post("hq", "/org/departments", {"branch_id": b["id"], "name": "DL Glass"})
        other = cls.post("hq", "/org/departments", {"branch_id": b["id"], "name": "DL Metal"})
        for name, role, dept in (("dl_hod", "hod", cls.d), ("dl_emp", "employee", cls.d), ("dl_out", "employee", other),
                                 ("dl_hod2", "hod", other)):
            cls.post("hq", "/org/users", {"username": name, "password": PW, "role": role, "dept_id": dept["id"]})
            cls.tok[name] = cls.login(name)
        cls.plain = cls.upload("roster.txt", PLAIN)
        cls.mixed = cls.upload("batch.txt", MIXED)
        cls.poster = cls.upload("poster.txt", HIDDEN_BY_DEFAULT, default_level="confidential")
        cls.locked = cls.upload("locked.txt", PLAIN, view_only="true")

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

    @classmethod
    def upload(cls, name, data, **form):
        r = cls.c.post("/documents", files={"file": (name, data, "text/plain")},
                       data={"dept_id": cls.d["id"], **form}, headers=cls.h("dl_hod"))
        assert r.status_code == 201, r.text
        return r.json()["id"]

    def get(self, who, doc):
        return self.c.get(f"/documents/{doc}/download", headers=self.h(who))

    def test_whole_readable_file_comes_back_byte_for_byte(self):
        for who in ("dl_emp", "dl_hod", "hq"):
            r = self.get(who, self.plain)
            self.assertEqual((r.status_code, r.content), (200, PLAIN), who)
        self.assertIn("roster.txt", r.headers["content-disposition"])
        self.assertTrue(self.c.get(f"/documents/{self.plain}/view", headers=self.h("dl_emp")).json()["download"]["allowed"])

    def test_one_restricted_passage_blocks_the_whole_file(self):
        r = self.get("dl_emp", self.mixed)
        self.assertEqual(r.status_code, 403)
        self.assertNotIn(b"DLSECRET", r.content)
        view = self.c.get(f"/documents/{self.mixed}/view", headers=self.h("dl_emp")).json()
        self.assertFalse(view["download"]["allowed"])
        self.assertIn("restricted", view["download"]["reason"])
        self.assertEqual(self.get("dl_hod", self.mixed).content, MIXED)

    def test_the_files_own_level_counts_even_if_every_passage_was_marked_lower(self):
        self.assertEqual(self.get("dl_emp", self.poster).status_code, 403)      # file is confidential by default
        self.assertEqual(self.get("dl_out", self.poster).status_code, 403)
        self.assertEqual(self.get("dl_hod", self.poster).status_code, 200)

    def test_analyse_a_stored_file_only_with_the_download_rule(self):
        sheet = self.upload("kiln.csv", b"Kiln,Hours\nA,4\nB,6\n")
        secret = self.upload("price.csv", b"Item,Price\nFrit,5150\n", default_level="confidential")
        ask = lambda who, doc, path="/analytics/analyse": self.c.post(path, data={"document_id": doc}, headers=self.h(who))
        r = ask("dl_emp", sheet)
        self.assertEqual((r.status_code, r.json()["filename"], r.json()["rows"]), (200, "kiln.csv", 2), r.text)
        self.assertEqual(ask("dl_emp", sheet, "/analytics/search/download").status_code, 200)
        for path in ("/analytics/analyse", "/analytics/clean/download", "/analytics/search"):
            r = ask("dl_emp", secret, path)
            self.assertEqual(r.status_code, 404, path)          # nothing of it is readable: it does not exist
            self.assertNotIn(b"5150", r.content)
            self.assertEqual(ask("dl_emp", self.mixed, path).status_code, 403, path)   # partly readable
        self.assertEqual(ask("dl_out", sheet).status_code, 404)
        self.assertEqual(ask("dl_hod", secret).status_code, 200)
        r = self.c.post("/analytics/compare", data={"document_id": sheet}, headers=self.h("dl_emp"),
                        files={"other": ("new.csv", b"Kiln,Hours\nA,5\nB,6\n")})
        self.assertEqual(r.json()["counts"]["changed"], 1, r.text)
        self.assertEqual(self.c.post("/analytics/analyse", headers=self.h("dl_emp")).status_code, 422)

    def test_outsiders_get_not_found(self):
        for doc in (self.plain, self.mixed):
            self.assertEqual(self.get("dl_out", doc).status_code, 404)
        self.assertEqual(self.c.get(f"/documents/{self.plain}/download").status_code, 401)

    def test_view_only_is_for_the_owning_management_to_set_and_override(self):
        self.assertEqual(self.get("dl_emp", self.locked).status_code, 403)
        self.assertEqual(self.get("dl_hod", self.locked).status_code, 200)
        patch = lambda who, v: self.c.patch(f"/documents/{self.locked}/view-only", json={"view_only": v}, headers=self.h(who))
        for who in ("dl_emp", "dl_hod2"):
            self.assertEqual(patch(who, False).status_code, 403, who)
        self.assertEqual(patch("dl_hod", False).status_code, 200)
        self.assertEqual(self.get("dl_emp", self.locked).status_code, 200)
        patch("dl_hod", True)

    def test_a_grant_gives_download_only_while_it_lasts_and_covers_everything(self):
        other = next(d for u in self.c.get("/org/tree", headers=self.h("hq")).json() for d in u["departments"]
                     if d["name"] == "DL Metal")
        g = self.post("dl_hod", "/grants", {"grantor_dept_id": self.d["id"], "grantee_type": "dept",
                                            "grantee_id": other["id"], "max_level": "internal"})
        self.assertEqual(self.get("dl_out", self.plain).status_code, 200)
        self.assertEqual(self.get("dl_out", self.mixed).status_code, 403)       # confidential paragraph not granted
        self.post("dl_hod", f"/grants/{g['id']}/revoke", {})
        self.assertEqual(self.get("dl_out", self.plain).status_code, 404)

    def test_downloads_and_refusals_are_recorded_and_missing_originals_explained(self):
        self.get("dl_emp", self.plain)
        self.get("dl_emp", self.mixed)
        actions = [a["action"] for a in self.c.get("/audit?username=dl_emp", headers=self.h("hq")).json()]
        self.assertIn("document_download", actions)
        self.assertIn("document_download_refused", actions)
        doc = self.upload("old.txt", PLAIN)
        with db.connection() as conn:
            conn.execute("DELETE FROM document_files WHERE document_id = %s", (doc,))
        r = self.get("dl_emp", doc)
        self.assertEqual(r.status_code, 404)
        self.assertIn("not kept", r.json()["detail"])
        self.c.delete(f"/documents/{doc}", headers=self.h("dl_hod"))
        with db.connection() as conn:
            self.assertIsNone(conn.execute("SELECT 1 FROM document_files WHERE document_id = %s", (doc,)).fetchone())


if __name__ == "__main__":
    unittest.main()
