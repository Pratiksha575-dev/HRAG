"""Questions about the organisation and about using HRAG, answered by the server through /chat: right answers, the same
limits as the screens, and everything else still left to the documents."""
import unittest
from unittest import mock

try:
    from dbsetup import PW
except ImportError:
    from tests.dbsetup import PW

from fastapi.testclient import TestClient  # noqa: E402

from app import chat_service, cli, db, orgfacts  # noqa: E402
from app.main import create_app  # noqa: E402


class DetectTests(unittest.TestCase):
    def test_organisation_and_how_to_questions_are_recognised(self):
        for q, kind in (("list all the projects in organization ?", "list"), ("list all projects i can see", "list"),
                        ("How many projects are there?", "count"), ("what projects do we have", "list"),
                        ("which departments are in CAI", "list"), ("who owns CDTRS?", "owner"),
                        ("who is working on CDTRS", "team"), ("which departments are working on CDTRS", "partners"),
                        ("who leads CDTRS", "lead"), ("who heads the machine learning department?", "head"),
                        ("who is my HOD", "head"), ("hi, how do I upload a document?", "howto"),
                        ("what are the privacy levels?", "howto"), ("how can I request access", "howto")):
            found = orgfacts.detect(q)
            self.assertEqual(found and found.kind, kind, q)

    def test_questions_for_the_documents_and_small_talk_are_left_alone(self):
        for q in ("what is the budget of CDTRS?", "list the projects that use lidar", "list the documents shared with me",
                  "how many people attended the trial?", "what is the CDTRS project about?", "how do I calibrate it?",
                  "what can I see?", "how does this work", "explain in detail", "how many cycles did the cell pass?"):
            self.assertIsNone(orgfacts.detect(q), q)


class OrganisationChatTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = TestClient(create_app())
        cls.c = cls.ctx.__enter__()
        with db.connection() as conn:
            cli.bootstrap_hq(conn, "hq", PW)
        cls.tok = {"hq": cls.login("hq")}
        cls.lab = cls.ok("hq", "/org/branches", {"name": "Orgfacts Optics Lab"})
        far = cls.ok("hq", "/org/branches", {"name": "Orgfacts Marine Lab"})
        cls.laser = cls.ok("hq", "/org/departments", {"branch_id": cls.lab["id"], "name": "Quasar Laser Department"})
        cls.tide = cls.ok("hq", "/org/departments", {"branch_id": far["id"], "name": "Tidal Study Department"})
        ids = {}
        for user, role, dept, name in (("of_hod_l", "hod", cls.laser, "Asha Verma"),
                                       ("of_emp_l", "employee", cls.laser, "Nikhil Das"),
                                       ("of_hod_t", "hod", cls.tide, "Rekha Nair"),
                                       ("of_emp_t", "employee", cls.tide, "Farid Khan")):
            ids[user] = cls.ok("hq", "/org/users", {"username": user, "password": PW, "role": role, "full_name": name,
                                                    "dept_id": dept["id"]})["id"]
            cls.tok[user] = cls.login(user)
        cls.beam = cls.ok("hq", "/projects", {"name": "Zephyrbeam Rangefinder", "owner_dept_id": cls.laser["id"]})
        cls.reef = cls.ok("hq", "/projects", {"name": "Corallite Reef Survey", "owner_dept_id": cls.tide["id"]})
        cls.ok("hq", f"/projects/{cls.beam['id']}/members", {"user_id": ids["of_emp_l"], "role": "pi"})

    @classmethod
    def tearDownClass(cls):
        cls.ctx.__exit__(None, None, None)

    @classmethod
    def login(cls, user):
        r = cls.c.post("/auth/login", json={"username": user, "password": PW})
        assert r.status_code == 200, r.text
        return r.json()["access_token"]

    @classmethod
    def ok(cls, who, path, body):
        r = cls.c.post(path, json=body, headers={"Authorization": f"Bearer {cls.tok[who]}"})
        assert r.status_code < 300, (path, r.text)
        return r.json() if r.content else None

    def ask(self, who, question, session=None):
        body = {"message": question, **({"session_id": session} if session else {})}
        with mock.patch.object(chat_service, "get_llm", side_effect=AssertionError("the model must not be called")):
            return self.ok(who, "/chat", body)

    def text(self, who, question):
        reply = self.ask(who, question)
        self.assertEqual((reply["status"], reply["citations"]), ("smalltalk", []), (question, reply["answer"]))
        return reply["answer"]

    def test_headquarters_gets_every_project(self):
        total = len(self.c.get("/projects", headers={"Authorization": f"Bearer {self.tok['hq']}"}).json())
        self.assertIn(f"There are {total} projects", self.text("hq", "how many projects are there?"))
        listed = self.text("hq", "list all projects under Orgfacts Optics Lab")
        self.assertIn("Zephyrbeam Rangefinder", listed)
        self.assertNotIn("Corallite", listed)

    def test_others_are_told_only_what_their_screens_show(self):
        listed = self.text("of_emp_l", "list all the projects in organization ?")
        self.assertIn("Zephyrbeam Rangefinder", listed)
        self.assertNotIn("Corallite", listed)
        self.assertIn("your part of the organisation", listed)
        # another department's project, head and team are not given away: the questions go to the document search
        for q in ("who owns Corallite Reef Survey", "who is working on Corallite", "who heads the tidal study department"):
            reply = self.c.post("/chat", json={"message": q},
                                headers={"Authorization": f"Bearer {self.tok['of_emp_l']}"}).json()
            self.assertNotEqual(reply["status"], "smalltalk", q)
            for secret in ("Corallite Reef", "Rekha", "Farid", "Tidal Study"):
                self.assertNotIn(secret, reply["answer"], q)
        self.assertIn("I can't list people", self.text("of_emp_l", "list all employees"))

    def test_owner_team_lead_and_head(self):
        self.assertIn("is owned by Orgfacts Optics Lab / Quasar Laser Department",
                      self.text("hq", "who owns the Zephyrbeam Rangefinder project?"))
        team = self.text("of_emp_l", "who is working on Zephyrbeam?")
        self.assertIn("Nikhil Das (Principal Investigator)", team)
        self.assertIn("led by Nikhil Das", self.text("of_hod_l", "who leads zephyrbeam"))
        self.assertIn("headed by Asha Verma", self.text("of_emp_l", "who is my HOD?"))
        self.assertIn("headed by Rekha Nair", self.text("hq", "who heads the tidal study department?"))

    def test_a_follow_up_about_it_means_the_project_just_named(self):
        first = self.ask("hq", "who owns Corallite Reef Survey?")
        again = self.ask("hq", "who is working on it?", first["session_id"])
        self.assertIn("Corallite Reef Survey", again["answer"])

    def test_how_to_replies_fit_the_role(self):
        self.assertIn("Requests & grants", self.text("of_hod_l", "how do i share a document?"))
        self.assertIn("Only a Department Head", self.text("of_emp_l", "how do i share a document?"))
        self.assertIn("press **Request access**", self.text("of_emp_l", "how to request access"))
        self.assertIn("Confidential", self.text("hq", "what are the privacy levels?"))

    def test_the_activity_log_says_what_kind_of_question_it_was(self):
        self.ask("of_emp_t", "how many projects are there?")
        rows = self.c.get("/audit", headers={"Authorization": f"Bearer {self.tok['hq']}"}).json()
        rows = rows if isinstance(rows, list) else rows.get("entries", rows.get("rows", []))
        self.assertTrue(any("about the organisation" in str(r) for r in rows))


if __name__ == "__main__":
    unittest.main()
