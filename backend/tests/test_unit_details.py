"""Descriptions of units and departments, written in Administration: who may write them, and who is told them."""
import unittest
from uuid import uuid4

try:
    from dbsetup import PW as PASSWORD
except ImportError:
    from tests.dbsetup import PW as PASSWORD

from fastapi.testclient import TestClient  # noqa: E402

from app import cli, db  # noqa: E402
from app.main import create_app  # noqa: E402


class UnitDetailsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = TestClient(create_app())
        cls.client = cls.ctx.__enter__()
        with db.connection() as conn:
            cli.bootstrap_hq(conn, "hq", PASSWORD)
        reply = cls.client.post("/auth/login", json={"username": "hq", "password": PASSWORD})
        cls.hq = {"Authorization": "Bearer " + reply.json()["access_token"]}
        tag = uuid4().hex[:6]
        cls.lab = cls._post(cls.hq, "/org/branches", {"name": f"Details Lab {tag}", "kind": "laboratory"})
        cls.other = cls._post(cls.hq, "/org/branches", {"name": f"Elsewhere Lab {tag}", "kind": "laboratory"})
        cls.dept = cls._post(cls.hq, "/org/departments", {"branch_id": cls.lab["id"], "name": f"Glazing {tag}"})
        cls.hidden = cls._post(cls.hq, "/org/departments", {"branch_id": cls.other["id"], "name": f"Kilns {tag}"})
        cls.director = cls._person(f"det.dir.{tag}", "director", branch_id=cls.lab["id"])
        cls.head = cls._person(f"det.head.{tag}", "hod", dept_id=cls.dept["id"])
        cls.staff = cls._person(f"det.staff.{tag}", "employee", dept_id=cls.dept["id"])

    @classmethod
    def tearDownClass(cls):
        cls.ctx.__exit__(None, None, None)

    @classmethod
    def _post(cls, who, path, body):
        reply = cls.client.post(path, json=body, headers=who)
        assert reply.status_code == 201, reply.text
        return reply.json()

    @classmethod
    def _person(cls, username, role, **where):
        cls._post(cls.hq, "/org/users", {"username": username, "password": PASSWORD, "role": role, **where})
        reply = cls.client.post("/auth/login", json={"username": username, "password": PASSWORD})
        return {"Authorization": "Bearer " + reply.json()["access_token"]}

    def unit(self, who, unit, **body):
        return self.client.patch(f"/org/branches/{unit['id']}", json=body, headers=who)

    def department(self, who, dept, **body):
        return self.client.patch(f"/org/departments/{dept['id']}", json=body, headers=who)

    def ask(self, who, message):
        return self.client.post("/chat", json={"message": message}, headers=who).json()

    def explored(self, who):
        return self.client.get("/org/explore", headers=who).json()

    def test_who_may_write_which_description(self):
        self.assertEqual(self.unit(self.director, self.lab, about="Glass and ceramics.").status_code, 200)
        self.assertEqual(self.unit(self.director, self.other, about="Not mine.").status_code, 403)
        self.assertEqual(self.unit(self.head, self.lab, about="Not a director.").status_code, 403)
        self.assertEqual(self.department(self.head, self.dept, about="Our own work.").status_code, 200)
        self.assertEqual(self.department(self.head, self.hidden, about="Not mine.").status_code, 403)
        self.assertEqual(self.department(self.director, self.hidden, about="Not mine.").status_code, 403)
        self.assertEqual(self.department(self.staff, self.dept, about="I am staff.").status_code, 403)
        self.assertEqual(self.department(self.head, self.dept, about="x" * 1501).status_code, 422)

    def test_shown_in_the_explorer_and_cleared_when_emptied(self):
        reply = self.department(self.head, self.dept, about="  Studies glazes.\r\nRuns two kilns.  ")
        self.assertEqual(reply.json()["about"], "Studies glazes.\nRuns two kilns.")
        mine = [d for u in self.explored(self.staff) for d in u["departments"] if d["id"] == self.dept["id"]]
        self.assertEqual(mine[0]["about"], "Studies glazes.\nRuns two kilns.")
        self.assertIsNone(self.department(self.head, self.dept, about="").json()["about"])
        town = self.unit(self.hq, self.other, town="Pune", code="ELS").json()
        self.assertEqual((town["town"], town["code"]), ("Pune", "ELS"))
        self.assertIsNone(self.unit(self.hq, self.other, town="").json()["town"])

    def test_the_assistant_tells_a_department_only_to_those_who_see_it(self):
        self.department(self.hq, self.dept, about="Studies celadon glazes.")
        self.department(self.hq, self.hidden, about="Fires stoneware at night.")
        reply = self.ask(self.staff, "tell me about my department")
        self.assertIn("celadon glazes", reply["answer"])
        reply = self.ask(self.staff, f"tell me about the {self.hidden['name']} department")
        self.assertNotIn("stoneware", reply["answer"])
        reply = self.ask(self.hq, f"tell me about the {self.hidden['name']} department")
        self.assertIn("stoneware", reply["answer"])

    def test_a_new_unit_description_is_answered(self):
        self.unit(self.director, self.lab, about="Works on porcelain insulators.")
        self.assertIn("porcelain insulators", self.ask(self.staff, f"tell me about {self.lab['name']}")["answer"])

    def test_importing_again_keeps_what_was_typed_here(self):
        from app import db, importer

        name = f"Reimport Lab {uuid4().hex[:6]}"
        spec = {"profile": {}, "units": [{"key": "a", "name": name, "kind": "laboratory", "about": "From the file.",
                                          "town": "Delhi", "update": True}],
                "retired": [], "departments": [], "people": [], "projects": [], "grants": [], "documents": []}
        importer.run(spec, "Unused-password-1")
        with db.connection() as conn:
            unit = conn.execute("SELECT id, about FROM branches WHERE name = %s", (name,)).fetchone()
        self.assertEqual(unit["about"], "From the file.")
        self.assertEqual(self.unit(self.hq, {"id": str(unit["id"])}, about="Typed by headquarters.").status_code, 200)
        spec["units"][0]["about"] = "A later file."
        importer.run(spec, "Unused-password-1")
        with db.connection() as conn:
            after = conn.execute("SELECT about, town FROM branches WHERE id = %s", (unit["id"],)).fetchone()
        self.assertEqual(after["about"], "Typed by headquarters.")


if __name__ == "__main__":
    unittest.main()
