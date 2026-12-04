"""Loading an organisation from a folder (app/importer.py), the NIART data, and the vector cache used by search."""
import json
import tempfile
import unittest
from pathlib import Path

try:
    from dbsetup import PW
except ImportError:
    from tests.dbsetup import PW

from fastapi.testclient import TestClient  # noqa: E402
from psycopg import sql  # noqa: E402

from app import cli, db, importer  # noqa: E402
from app.main import create_app  # noqa: E402

NIART = Path(__file__).resolve().parents[2] / "data" / "niart"

ORG = {
    "units": [{"key": "lab", "name": "IM Lab", "kind": "laboratory", "parent": "cl"},       # child listed first
              {"key": "cl", "name": "IM Cluster", "kind": "cluster"}],
    "departments": [{"key": "a", "unit": "lab", "name": "IM Alloys"}, {"key": "b", "unit": "lab", "name": "IM Coatings"}],
    "people": [{"username": "im_head_a", "full_name": "Head A", "role": "hod", "department": "a"},
               {"username": "im_emp_b", "full_name": "Emp B", "role": "employee", "department": "b"}],
    "projects": [{"key": "p", "name": "IM Joint", "department": "a", "partners": ["b"],
                  "team": [{"username": "im_emp_b"}]}],
    "grants": [{"from": "a", "to": {"person": "im_emp_b"}, "level": "public"}],
}
PEOPLE = "username,full_name,job_title,role,department,unit\nim_dir,Director Lab,Laboratory Director,director,,lab\n"
DOCS = ("file,department,project,level,restricted,share_with_partners,type\n"
        "docs/joint.txt,a,p,internal,no,yes,Report\n"
        "docs/secret.txt,a,p,confidential,yes,no,Budget\n")


def folder(tmp: str, org=ORG, docs=DOCS, people=PEOPLE) -> Path:
    root = Path(tmp)
    (root / "docs").mkdir(exist_ok=True)
    (root / "org.json").write_text(json.dumps(org), encoding="utf-8")
    (root / "people.csv").write_text(people, encoding="utf-8-sig")
    (root / "documents.csv").write_text(docs, encoding="utf-8")
    (root / "docs" / "joint.txt").write_text("Quasar coating joint results show IMPUBLIC-11 wear resistance.", encoding="utf-8")
    (root / "docs" / "secret.txt").write_text("Quasar coating supplier price is IMSECRET-22.", encoding="utf-8")
    return root


class ImportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = TestClient(create_app())
        cls.c = cls.ctx.__enter__()
        with db.connection() as conn:
            cli.bootstrap_hq(conn, "im_hq", PW)
        cls.tmp = tempfile.TemporaryDirectory()
        cls.spec = importer.read(folder(cls.tmp.name))
        cls.stats = importer.run(cls.spec, PW)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()
        cls.ctx.__exit__(None, None, None)

    def token(self, who):
        r = self.c.post("/auth/login", json={"username": who, "password": PW})
        self.assertEqual(r.status_code, 200, r.text)
        return {"Authorization": f"Bearer {r.json()['access_token']}"}

    def ask(self, who, question):
        r = self.c.post("/chat", json={"message": question}, headers=self.token(who))
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def test_everything_is_created_and_a_second_run_adds_nothing(self):
        s = self.stats
        self.assertEqual([s[k] for k in ("units", "departments", "people", "projects", "grants", "documents")],
                         [2, 2, 3, 1, 1, 2])
        self.assertEqual(s["failed"], [])
        again = importer.run(self.spec, "Another-pass-9")
        self.assertEqual([again[k] for k in ("units", "departments", "people", "projects", "grants", "documents")], [0] * 6)
        self.token("im_emp_b")                                     # the earlier password still works

    def test_labels_from_the_spreadsheet_are_enforced(self):
        partner = self.ask("im_emp_b", "Quasar coating joint results wear resistance")
        self.assertIn("IMPUBLIC-11", json.dumps(partner))          # shared with the project's partner team
        self.assertNotIn("IMSECRET-22", json.dumps(self.ask("im_emp_b", "Quasar coating supplier price")))
        self.assertIn("IMSECRET-22", json.dumps(self.ask("im_head_a", "Quasar coating supplier price")))

    def test_a_label_changed_in_the_database_applies_at_once_despite_the_vector_cache(self):
        question = "Quasar coating joint results wear resistance"
        self.assertIn("IMPUBLIC-11", json.dumps(self.ask("im_emp_b", question)))       # vectors are now cached
        with db.connection() as conn:
            schema = conn.execute("SELECT rag_schema FROM departments WHERE name = 'IM Alloys'").fetchone()["rag_schema"]
            table = sql.Identifier(schema)
            before = conn.execute(sql.SQL("SELECT id, level FROM {}.chunks WHERE partner_shared").format(table)).fetchall()
            conn.execute(sql.SQL("UPDATE {}.chunks SET partner_shared = false").format(table))
        try:
            self.assertNotIn("IMPUBLIC-11", json.dumps(self.ask("im_emp_b", question)))
        finally:
            with db.connection() as conn:
                conn.execute(sql.SQL("UPDATE {}.chunks SET partner_shared = true WHERE id = ANY(%s)").format(table),
                             ([r["id"] for r in before],))
        self.assertIn("IMPUBLIC-11", json.dumps(self.ask("im_emp_b", question)))

    def test_every_problem_is_reported_and_nothing_is_written(self):
        bad = json.loads(json.dumps(ORG))
        bad["departments"].append({"key": "x", "unit": "nowhere", "name": "Lost"})
        bad["people"].append({"username": "im_head2", "role": "hod", "department": "a"})
        bad["projects"][0]["team"].append({"username": "ghost"})
        docs = DOCS + "docs/missing.txt,a,,internal,no,no,\n../outside.txt,a,,secretest,no,yes,\n"
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(importer.ImportProblem) as caught:
                importer.read(folder(tmp, bad, docs))
        text = "\n".join(caught.exception.problems)
        for expected in ("unknown unit 'nowhere'", "two heads", "'ghost' is not in the people list", "missing.txt",
                         "outside.txt", "level must be one of", "sharing with partners"):
            self.assertIn(expected, text)

    def test_niart_folder_is_valid_and_matches_the_chart(self):
        spec = importer.read(NIART)
        kinds = [u["kind"] for u in spec["units"]]
        self.assertEqual((kinds.count("headquarters"), kinds.count("cluster"), kinds.count("laboratory")), (1, 7, 28))
        self.assertEqual(len(spec["departments"]), 107 + 8)
        research = [d for d in spec["departments"] if d["unit"] != "hq"]
        self.assertTrue(all(d["name"].endswith(" Department") for d in research))
        self.assertEqual(sum(1 for d in spec["departments"] if d.get("audit_wide")), 1)
        roles = [p["role"] for p in spec["people"]]
        self.assertEqual((roles.count("hq"), roles.count("director"), roles.count("hod"), len(roles)),
                         (1, 35, 115, 587))
        self.assertEqual(len({p["full_name"] for p in spec["people"]}), 587)
        from importlib.util import module_from_spec, spec_from_file_location
        loader = spec_from_file_location("build_niart", NIART / "build_niart.py")
        module = module_from_spec(loader)
        loader.loader.exec_module(module)
        self.assertEqual(module.build(), json.loads((NIART / "org.json").read_text(encoding="utf-8")),
                         "org.json is out of date: run data/niart/build_niart.py")


if __name__ == "__main__":
    unittest.main()
