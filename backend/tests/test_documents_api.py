"""Projects + document ingestion API (real PostgreSQL, fake embedder). See dbsetup.py."""
import io
import unittest
from unittest import mock

try:
    from dbsetup import PW
except ImportError:
    from tests.dbsetup import PW

from fastapi.testclient import TestClient  # noqa: E402
from psycopg import sql  # noqa: E402

from app import cli, db  # noqa: E402
from app.embeddings import EmbeddingError, FakeEmbedder  # noqa: E402
from app.main import create_app  # noqa: E402

SECRET = "ZEBRA-4417-SECRET"


class DocsApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = TestClient(create_app())
        cls.c = cls.ctx.__enter__()
        with db.connection() as conn:
            cli.bootstrap_hq(conn, "hq", PW)
        cls.hq = cls.login("hq")
        mk = lambda path, body, tok=None: cls.post(tok or cls.hq, path, body).json()
        cls.bX = mk("/org/branches", {"name": "Docs Branch X"})
        cls.bY = mk("/org/branches", {"name": "Docs Branch Y"})
        cls.dXh = mk("/org/departments", {"branch_id": cls.bX["id"], "name": "Health"})
        cls.dXe = mk("/org/departments", {"branch_id": cls.bX["id"], "name": "Energy"})
        cls.dYh = mk("/org/departments", {"branch_id": cls.bY["id"], "name": "Health"})
        for name, role, kw in [
            ("d_dirX", "director", {"branch_id": cls.bX["id"]}),
            ("d_dirY", "director", {"branch_id": cls.bY["id"]}),
            ("d_hodXh", "hod", {"dept_id": cls.dXh["id"]}),
            ("d_hodXe", "hod", {"dept_id": cls.dXe["id"]}),
            ("d_empXh", "employee", {"dept_id": cls.dXh["id"]}),
        ]:
            r = cls.post(cls.hq, "/org/users", {"username": name, "password": PW, "role": role, **kw})
            assert r.status_code == 201, r.text
        cls.tok = {n: cls.login(n) for n in ("d_dirX", "d_dirY", "d_hodXh", "d_hodXe", "d_empXh")}

    @classmethod
    def tearDownClass(cls):
        cls.ctx.__exit__(None, None, None)

    # helpers
    @classmethod
    def login(cls, u):
        r = cls.c.post("/auth/login", json={"username": u, "password": PW})
        assert r.status_code == 200, r.text
        return r.json()["access_token"]

    @classmethod
    def post(cls, tok, path, body):
        return cls.c.post(path, json=body, headers={"Authorization": f"Bearer {tok}"})

    def get(self, tok, path):
        return self.c.get(path, headers={"Authorization": f"Bearer {tok}"})

    def upload(self, tok, dept, text="Some plain text about health clinics.", name="a.txt", **form):
        data = {"dept_id": dept["id"], **{k: str(v) for k, v in form.items()}}
        return self.c.post("/documents", data=data, files={"file": (name, io.BytesIO(text.encode()))},
                           headers={"Authorization": f"Bearer {tok}"})

    def chunks(self, dept):
        with db.connection() as conn:
            schema = conn.execute("SELECT rag_schema FROM departments WHERE id=%s", (dept["id"],)).fetchone()["rag_schema"]
            return conn.execute(sql.SQL("SELECT * FROM {}.chunks ORDER BY id").format(sql.Identifier(schema))).fetchall()

    def n_docs(self, filename):
        with db.connection() as conn:
            return conn.execute("SELECT count(*) AS n FROM documents WHERE filename=%s", (filename,)).fetchone()["n"]

    def test_reprocessing_cuts_stored_documents_again_and_keeps_their_labels(self):
        from app.chunking import embedding_text
        from app.embeddings import from_bytes
        from app.reindex import reindex
        text = "Open words about pumps.\n\n[[CONFIDENTIAL]]\n\nThe pump price is five lakh.\n\n[[/CONFIDENTIAL]]"
        for name, body in (("again.txt", text), ("no_original.txt", "Older upload about valves.")):
            r = self.upload(self.tok["d_hodXe"], self.dXe, body, name=name)
            self.assertEqual(r.status_code, 201, r.text)
        mine = ("SELECT id FROM documents WHERE filename IN ('again.txt', 'no_original.txt')")
        with db.connection() as conn:
            ids = [r["id"] for r in conn.execute(mine).fetchall()]
            schema = sql.Identifier(conn.execute("SELECT rag_schema FROM departments WHERE id=%s",
                                                 (self.dXe["id"],)).fetchone()["rag_schema"])

        def clear():
            with db.connection() as conn:
                conn.execute(sql.SQL("DELETE FROM {}.chunks WHERE document_id = ANY(%s)").format(schema), (ids,))
                conn.execute("DELETE FROM documents WHERE id = ANY(%s)", (ids,))
        self.addCleanup(clear)
        stored = lambda: [(c["content"], c["level"]) for c in self.chunks(self.dXe) if c["document_id"] in ids]
        before = stored()
        with db.connection() as conn:                       # as if cut the old way, one of them without an original
            conn.execute(sql.SQL("UPDATE {}.chunks SET content = 'old cut' WHERE document_id = ANY(%s)").format(schema),
                         (ids,))
            conn.execute("DELETE FROM document_files WHERE document_id = "
                         "(SELECT id FROM documents WHERE filename = 'no_original.txt')")
        result = reindex(log=lambda m: None)
        self.assertIn("no_original.txt", result["no_original"])
        after = stored()
        self.assertEqual(sorted(after), sorted([b for b in before if "valves" not in b[0]] + [("old cut", "internal")]))
        self.assertIn(("The pump price is five lakh.", "confidential"), after)
        vector = next(from_bytes(c["embedding"]) for c in self.chunks(self.dXe) if "pump price" in c["content"])
        expected = FakeEmbedder().embed_query(embedding_text("The pump price is five lakh.", "again.txt"))
        self.assertTrue((vector == expected).all())

    def test_reprocessing_changes_nothing_without_the_embedding_model(self):
        from app.reindex import reindex
        broken = mock.Mock()
        broken.embed_query.side_effect = EmbeddingError("down")
        before = [c["id"] for c in self.chunks(self.dXe)]
        with mock.patch("app.reindex.get_embedder", return_value=broken), self.assertRaises(EmbeddingError):
            reindex(log=lambda m: None)
        self.assertEqual([c["id"] for c in self.chunks(self.dXe)], before)

    # ------------------------------------------------------------ projects
    def test_project_authority_and_scoping(self):
        body = lambda n, d, **k: {"name": n, "owner_dept_id": d["id"], **k}
        self.assertEqual(self.post(self.tok["d_hodXh"], "/projects", body("P-own", self.dXh)).status_code, 201)
        self.assertEqual(self.post(self.tok["d_hodXh"], "/projects", body("P-other", self.dXe)).status_code, 403)
        self.assertEqual(self.post(self.tok["d_empXh"], "/projects", body("P-emp", self.dXh)).status_code, 403)
        self.assertEqual(self.post(self.tok["d_dirX"], "/projects", body("P-dir", self.dXe)).status_code, 201)
        self.assertEqual(self.post(self.tok["d_dirX"], "/projects", body("P-xb", self.dYh)).status_code, 403)
        self.assertEqual(self.post(self.hq, "/projects", body("P-hq", self.dYh)).status_code, 201)
        # duplicate name (case-insensitive) in the same dept -> 409
        self.assertEqual(self.post(self.tok["d_hodXh"], "/projects", body("p-OWN", self.dXh)).status_code, 409)
        # same name in another dept is fine
        self.assertEqual(self.post(self.hq, "/projects", body("P-own", self.dXe)).status_code, 201)
        # unknown participant
        bad = body("P-bad", self.dXh, participant_dept_ids=["00000000-0000-0000-0000-000000000000"])
        self.assertEqual(self.post(self.tok["d_hodXh"], "/projects", bad).status_code, 404)

    def test_project_listing_includes_participating_depts(self):
        pr = self.post(self.hq, "/projects", {"name": "Span-X-Y", "owner_dept_id": self.dXe["id"],
                                              "participant_dept_ids": [self.dYh["id"]]})
        self.assertEqual(pr.status_code, 201, pr.text)
        names = lambda t: {p["name"] for p in self.get(t, "/projects").json()}
        self.assertIn("Span-X-Y", names(self.hq))
        self.assertIn("Span-X-Y", names(self.tok["d_hodXe"]))   # owner dept
        self.assertIn("Span-X-Y", names(self.tok["d_dirX"]))    # owner dept in branch
        self.assertIn("Span-X-Y", names(self.tok["d_dirY"]))    # participating dept in branch
        self.assertNotIn("Span-X-Y", names(self.tok["d_hodXh"]))  # unrelated dept
        self.assertNotIn("Span-X-Y", names(self.tok["d_empXh"]))

    # ----------------------------------------------------------- uploads
    def test_chunks_land_only_in_owning_dept_with_labels(self):
        text = f"Public intro paragraph.\n\n[[CONFIDENTIAL]]Contract value {SECRET}.[[/CONFIDENTIAL]]\n\n[[DEPT-ONLY]]Internal gossip.[[/DEPT-ONLY]]"
        r = self.upload(self.tok["d_hodXh"], self.dXh, text, "labels.txt", default_level="internal")
        self.assertEqual(r.status_code, 201, r.text)
        self.assertEqual(r.json()["max_level"], "confidential")
        mine = [c for c in self.chunks(self.dXh) if c["document_id"] == __import__("uuid").UUID(r.json()["id"])]
        self.assertEqual(len(mine), 3)
        by = {c["content"][:6]: c for c in mine}
        self.assertEqual((by["Public"]["level"], by["Public"]["shareable"]), ("internal", True))
        self.assertEqual((by["Contra"]["level"], by["Contra"]["shareable"]), ("confidential", True))
        self.assertEqual((by["Intern"]["level"], by["Intern"]["shareable"]), ("internal", False))
        self.assertTrue(all(c["embedding"] and len(bytes(c["embedding"])) == FakeEmbedder.dim * 4 for c in mine))
        self.assertTrue(all(SECRET not in c["content"] or c["level"] == "confidential" for c in mine))
        # nothing leaked into any other leaf schema
        for other in (self.dXe, self.dYh):
            self.assertFalse([c for c in self.chunks(other) if SECRET in c["content"]])
        with db.connection() as conn:
            a = conn.execute("SELECT * FROM audit_log WHERE action='upload' ORDER BY id DESC LIMIT 1").fetchone()
        self.assertNotIn(SECRET, str(a["detail"]))

    def test_document_level_and_dept_only_flags_stored(self):
        r = self.upload(self.tok["d_hodXh"], self.dXh, "Everything here is dept only.", "flags.txt",
                        default_level="confidential", shareable="false")
        self.assertEqual(r.status_code, 201, r.text)
        doc = self.get(self.tok["d_hodXh"], f"/documents/{r.json()['id']}").json()
        self.assertEqual((doc["default_level"], doc["shareable"], doc["max_level"]), ("confidential", False, "confidential"))
        ch = [c for c in self.chunks(self.dXh) if c["content"].startswith("Everything here")]
        self.assertEqual((ch[0]["level"], ch[0]["shareable"]), ("confidential", False))

    def test_employee_clearance(self):
        e = self.tok["d_empXh"]
        self.assertEqual(self.upload(e, self.dXh, "ok text", "emp_ok.txt").status_code, 201)
        self.assertEqual(self.upload(e, self.dXh, "x", "emp_c1.txt", default_level="confidential").status_code, 403)
        r = self.upload(e, self.dXh, "fine [[CONFIDENTIAL]]nope[[/CONFIDENTIAL]]", "emp_c2.txt")
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.n_docs("emp_c1.txt") + self.n_docs("emp_c2.txt"), 0)

    def test_cross_dept_and_cross_branch_upload_forbidden(self):
        self.assertEqual(self.upload(self.tok["d_hodXh"], self.dXe, name="x1.txt").status_code, 403)
        self.assertEqual(self.upload(self.tok["d_empXh"], self.dXe, name="x2.txt").status_code, 403)
        self.assertEqual(self.upload(self.tok["d_dirX"], self.dYh, name="x3.txt").status_code, 403)
        self.assertEqual(self.upload(self.tok["d_dirX"], self.dXe, name="x4.txt").status_code, 201)  # own branch
        self.assertEqual(self.upload(self.hq, self.dYh, name="x5.txt").status_code, 201)
        self.assertEqual(self.upload(self.tok["d_hodXh"], self.dXh, name="x6.txt").status_code, 201)
        self.assertEqual(self.n_docs("x1.txt") + self.n_docs("x2.txt") + self.n_docs("x3.txt"), 0)

    def test_project_must_belong_to_dept(self):
        own = self.post(self.tok["d_hodXh"], "/projects", {"name": "Doc-proj", "owner_dept_id": self.dXh["id"]}).json()
        other = self.post(self.hq, "/projects", {"name": "Doc-proj-other", "owner_dept_id": self.dYh["id"]}).json()
        ok = self.upload(self.tok["d_hodXh"], self.dXh, name="p1.txt", project_id=own["id"])
        self.assertEqual(ok.status_code, 201, ok.text)
        self.assertEqual([c for c in self.chunks(self.dXh) if str(c["project_id"]) == own["id"]][0]["level"], "internal")
        self.assertEqual(self.upload(self.tok["d_hodXh"], self.dXh, name="p2.txt", project_id=other["id"]).status_code, 400)
        bogus = "00000000-0000-0000-0000-000000000000"
        self.assertEqual(self.upload(self.tok["d_hodXh"], self.dXh, name="p3.txt", project_id=bogus).status_code, 400)
        # a participating dept may attach documents to a project it takes part in
        span = self.post(self.hq, "/projects", {"name": "Doc-span", "owner_dept_id": self.dYh["id"],
                                                "participant_dept_ids": [self.dXh["id"]]}).json()
        self.assertEqual(self.upload(self.tok["d_hodXh"], self.dXh, name="p4.txt", project_id=span["id"]).status_code, 201)

    def test_bad_inputs(self):
        h = self.tok["d_hodXh"]
        self.assertEqual(self.upload(h, self.dXh, name="evil.exe").status_code, 415)
        self.assertEqual(self.upload(h, self.dXh, name="noext").status_code, 415)
        self.assertEqual(self.upload(h, self.dXh, "   \n  ", "empty.txt").status_code, 422)
        self.assertEqual(self.upload(h, self.dXh, "x", "lvl.txt", default_level="secret").status_code, 422)
        bad_pdf = self.c.post("/documents", data={"dept_id": self.dXh["id"]},
                              files={"file": ("bad.pdf", io.BytesIO(b"not a pdf"))},
                              headers={"Authorization": f"Bearer {h}"})
        self.assertEqual(bad_pdf.status_code, 422)
        self.assertEqual(self.c.post("/documents", data={"dept_id": self.dXh["id"]},
                                     files={"file": ("a.txt", io.BytesIO(b"x"))}).status_code, 401)

    def test_size_limit(self):
        from app.config import get_settings
        with mock.patch("app.config.Settings.max_upload_mb", 0, create=True), \
             mock.patch("app.ingest.get_settings", return_value=mock.Mock(max_upload_mb=0, chunk_chars=900)), \
             mock.patch("app.routers.documents.get_settings", return_value=mock.Mock(max_upload_mb=0)):
            r = self.upload(self.tok["d_hodXh"], self.dXh, "too big", "big.txt")
        self.assertEqual(r.status_code, 413)
        self.assertEqual(self.n_docs("big.txt"), 0)
        self.assertGreater(get_settings().max_upload_mb, 0)

    def test_embedder_failure_stores_nothing(self):
        class Broken:
            def embed_documents(self, texts):
                raise EmbeddingError("ollama down")
        before = len(self.chunks(self.dXh))
        with mock.patch("app.ingest.get_embedder", return_value=Broken()):
            r = self.upload(self.tok["d_hodXh"], self.dXh, "text to embed", "fail.txt")
        self.assertEqual(r.status_code, 502)
        self.assertEqual(self.n_docs("fail.txt"), 0)
        self.assertEqual(len(self.chunks(self.dXh)), before)

    def test_db_failure_mid_insert_rolls_back(self):
        """Documents row and chunks are one transaction: a chunk-insert failure leaves no document."""
        before = len(self.chunks(self.dXh))
        with mock.patch("app.ingest.to_bytes", side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                self.upload(self.tok["d_hodXh"], self.dXh, "rollback me", "rollback.txt")
        self.assertEqual(self.n_docs("rollback.txt"), 0)
        self.assertEqual(len(self.chunks(self.dXh)), before)

    # ------------------------------------------------- list / get / delete
    def test_list_and_get_scoping(self):
        h = self.tok["d_hodXh"]
        pub = self.upload(h, self.dXh, "visible to all", "ls_internal.txt").json()
        sec = self.upload(h, self.dXh, "x [[CONFIDENTIAL]]y[[/CONFIDENTIAL]]", "ls_secret.txt").json()
        other = self.upload(self.tok["d_hodXe"], self.dXe, "energy doc", "ls_energy.txt").json()
        names = lambda t, q="": {d["filename"] for d in self.get(t, "/documents" + q).json()}
        self.assertTrue({"ls_internal.txt", "ls_secret.txt"} <= names(h))
        self.assertNotIn("ls_energy.txt", names(h))
        e = self.tok["d_empXh"]
        self.assertIn("ls_internal.txt", names(e))
        self.assertNotIn("ls_secret.txt", names(e))                        # employees: no confidential docs
        self.assertEqual(self.get(e, f"/documents/{sec['id']}").status_code, 404)
        self.assertEqual(self.get(e, f"/documents/{pub['id']}").status_code, 200)
        self.assertEqual(self.get(h, f"/documents/{other['id']}").status_code, 404)   # other dept: hidden
        self.assertEqual(self.get(self.tok["d_dirY"], f"/documents/{pub['id']}").status_code, 404)
        self.assertEqual(self.get(self.tok["d_dirX"], f"/documents/{other['id']}").status_code, 200)
        self.assertEqual(self.get(h, f"/documents?dept_id={self.dXe['id']}").status_code, 403)
        self.assertIn("ls_energy.txt", names(self.tok["d_dirX"], f"?dept_id={self.dXe['id']}"))
        self.assertEqual(self.get(self.tok["d_dirY"], f"/documents?dept_id={self.dXe['id']}").status_code, 403)
        self.assertTrue({"ls_energy.txt", "ls_secret.txt"} <= names(self.hq))

    def test_delete_removes_chunks_and_is_authorized(self):
        h = self.tok["d_hodXh"]
        doc = self.upload(h, self.dXh, "para one.\n\npara two [[CONFIDENTIAL]]c[[/CONFIDENTIAL]]", "del.txt").json()
        keep = self.upload(h, self.dXh, "keep me around", "keepme.txt").json()
        self.assertEqual(self.c.delete(f"/documents/{doc['id']}", headers={"Authorization": f"Bearer {self.tok['d_empXh']}"}).status_code, 403)
        self.assertEqual(self.c.delete(f"/documents/{doc['id']}", headers={"Authorization": f"Bearer {self.tok['d_hodXe']}"}).status_code, 403)
        self.assertEqual(self.c.delete(f"/documents/{doc['id']}", headers={"Authorization": f"Bearer {self.tok['d_dirY']}"}).status_code, 403)
        self.assertEqual(self.c.delete(f"/documents/{doc['id']}", headers={"Authorization": f"Bearer {h}"}).status_code, 204)
        import uuid
        self.assertFalse([c for c in self.chunks(self.dXh) if c["document_id"] == uuid.UUID(doc["id"])])
        self.assertTrue([c for c in self.chunks(self.dXh) if c["document_id"] == uuid.UUID(keep["id"])])
        self.assertEqual(self.get(h, f"/documents/{doc['id']}").status_code, 404)
        self.assertEqual(self.c.delete(f"/documents/{doc['id']}", headers={"Authorization": f"Bearer {h}"}).status_code, 404)
        self.assertEqual(self.c.delete(f"/documents/{keep['id']}", headers={"Authorization": f"Bearer {self.tok['d_dirX']}"}).status_code, 204)

    # ------------------------------------------------------- clearance override
    def test_clearance_override_lifecycle(self):
        emp = self.post(self.hq, "/org/users", {"username": "d_empXh2", "password": PW, "role": "employee",
                                                "dept_id": self.dXh["id"]}).json()
        et = self.login("d_empXh2")
        secret_doc = self.upload(self.tok["d_hodXh"], self.dXh, "a [[CONFIDENTIAL]]b[[/CONFIDENTIAL]]", "cl_secret.txt").json()
        names = lambda: {d["filename"] for d in self.get(et, "/documents").json()}
        self.assertEqual(self.upload(et, self.dXh, "x [[CONFIDENTIAL]]y[[/CONFIDENTIAL]]", "cl_up1.txt").status_code, 403)
        self.assertNotIn("cl_secret.txt", names())
        patch = lambda tok, uid, body: self.c.patch(f"/org/users/{uid}/clearance", json=body,
                                                    headers={"Authorization": f"Bearer {tok}"})
        # who may set it
        self.assertEqual(patch(et, emp["id"], {"clearance": "confidential"}).status_code, 403)          # self / employee
        self.assertEqual(patch(self.tok["d_hodXe"], emp["id"], {"clearance": "confidential"}).status_code, 403)  # other dept HOD
        self.assertEqual(patch(self.tok["d_dirY"], emp["id"], {"clearance": "confidential"}).status_code, 403)  # other branch
        self.assertEqual(patch(self.tok["d_hodXh"], emp["id"], {"clearance": "secret"}).status_code, 422)
        hod_row = next(u for u in self.get(self.hq, "/org/users").json() if u["username"] == "d_hodXh")
        self.assertEqual(patch(self.hq, hod_row["id"], {"clearance": "confidential"}).status_code, 400)  # not an employee
        # HOD grants it: effective on the very next request, no new login needed
        r = patch(self.tok["d_hodXh"], emp["id"], {"clearance": "confidential"})
        self.assertEqual((r.status_code, r.json()["clearance"]), (200, "confidential"))
        self.assertIn("cl_secret.txt", names())
        self.assertEqual(self.get(et, f"/documents/{secret_doc['id']}").status_code, 200)
        self.assertEqual(self.upload(et, self.dXh, "x [[CONFIDENTIAL]]y[[/CONFIDENTIAL]]", "cl_up2.txt").status_code, 201)
        # still bounded to the own department
        self.assertEqual(self.upload(et, self.dXe, name="cl_up3.txt").status_code, 403)
        # revoke: back to the role default immediately
        self.assertEqual(patch(self.tok["d_dirX"], emp["id"], {"clearance": None}).status_code, 200)
        self.assertNotIn("cl_secret.txt", names())
        with db.connection() as conn:
            n = conn.execute("SELECT count(*) AS n FROM audit_log WHERE action='user_set_clearance'").fetchone()["n"]
        self.assertGreaterEqual(n, 2)


if __name__ == "__main__":
    unittest.main()
