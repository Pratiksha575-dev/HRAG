"""Co-working: invitations, requests to join, who may decide, what is revealed, what is shared, and that ending it
takes every access with it. Checked end to end through /chat."""
import io
import unittest
from unittest import mock

try:
    from dbsetup import PW
except ImportError:
    from tests.dbsetup import PW

from fastapi.testclient import TestClient  # noqa: E402

from app import chat_service, cli, db  # noqa: E402
from app.main import create_app  # noqa: E402


class CoworkApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = TestClient(create_app())
        cls.c = cls.ctx.__enter__()
        with db.connection() as conn:
            cli.bootstrap_hq(conn, "hq", PW)
        cls.tok = {"hq": cls.login("hq")}
        north = cls.ok("hq", "/org/branches", {"name": "Cowork Lab North"})
        cls.south = cls.ok("hq", "/org/branches", {"name": "Cowork Lab South"})
        cls.a = cls.ok("hq", "/org/departments", {"branch_id": north["id"], "name": "CW Stone"})
        cls.b = cls.ok("hq", "/org/departments", {"branch_id": cls.south["id"], "name": "CW Water"})
        cls.b2 = cls.ok("hq", "/org/departments", {"branch_id": cls.south["id"], "name": "CW Wind"})
        cls.ids = {}
        for name, role, dept in (("cw_hod_a", "hod", cls.a), ("cw_hod_b", "hod", cls.b), ("cw_hod_b2", "hod", cls.b2),
                                 ("cw_emp_a", "employee", cls.a), ("cw_emp_b", "employee", cls.b)):
            cls.ids[name] = cls.ok("hq", "/org/users",
                                   {"username": name, "password": PW, "role": role, "dept_id": dept["id"]})["id"]
            cls.tok[name] = cls.login(name)
        cls.ok("hq", "/org/users", {"username": "cw_dir_s", "password": PW, "role": "director",
                                    "branch_id": cls.south["id"]})
        cls.tok["cw_dir_s"] = cls.login("cw_dir_s")

    @classmethod
    def tearDownClass(cls):
        cls.ctx.__exit__(None, None, None)

    # ------------------------------------------------------------ helpers
    @classmethod
    def login(cls, u):
        r = cls.c.post("/auth/login", json={"username": u, "password": PW})
        assert r.status_code == 200, r.text
        return r.json()["access_token"]

    @classmethod
    def h(cls, who):
        return {"Authorization": f"Bearer {cls.tok[who]}"}

    @classmethod
    def ok(cls, who, path, body, method="POST"):
        r = cls.c.request(method, path, json=body, headers=cls.h(who))
        assert r.status_code < 300, (path, r.text)
        return r.json() if r.content else None

    def call(self, who, method, path, body=None):
        return self.c.request(method, path, json=body, headers=self.h(who))

    def get(self, who, path):
        r = self.call(who, "GET", path)
        self.assertEqual(r.status_code, 200, (path, r.text))
        return r.json()

    def status(self, who, question):
        return self.ok(who, "/chat", {"message": question})["status"]

    def project(self, name, who="cw_hod_a", dept=None, **extra):
        return self.ok(who, "/projects", {"name": name, "owner_dept_id": (dept or self.a)["id"], **extra})

    def upload(self, who, dept, project, text, name):
        r = self.c.post("/documents", data={"dept_id": dept["id"], "project_id": project["id"],
                                            "default_level": "internal"},
                        files={"file": (name, io.BytesIO(text.encode()))}, headers=self.h(who))
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()

    def partners(self, project):
        return next(p for p in self.get("hq", "/projects") if p["id"] == project["id"])["participant_dept_ids"]

    def item(self, who, project, dept):
        return next(x for x in self.get(who, "/cowork/requests")
                    if x["project_id"] == project["id"] and x["dept_id"] == dept["id"])

    def decide(self, who, item, accept=True, **extra):
        return self.call(who, "POST", f"/cowork/requests/{item['id']}/decide", {"accept": accept, **extra})

    def news(self, who):
        return self.get(who, "/notifications")

    def seen_all(self, *people):
        for who in people:
            for box in ("mine", "grants", "cowork"):
                self.ok(who, "/notifications/seen", {"box": box})

    def grant(self, who, grantor, kind, grantee, project):
        return self.ok(who, "/grants", {"grantor_dept_id": grantor["id"], "grantee_type": kind, "grantee_id": grantee,
                                        "project_id": project["id"], "max_level": "internal"})

    # ------------------------------------------------------------ tests
    def test_an_invitation_joins_nobody_until_it_is_accepted(self):
        question = "Basalt vesicle counting ledger"
        p = self.project("CW Basalt")
        self.upload("cw_hod_a", self.a, p, f"{question} of the east quarry.", "basalt.txt")
        self.seen_all("cw_hod_a", "cw_hod_b", "cw_emp_b")
        before = self.news("cw_hod_b")["inbox"]

        sent = self.ok("cw_hod_a", f"/projects/{p['id']}/partners", {"dept_id": self.b["id"]})
        self.assertTrue(sent["invited"])
        self.assertEqual(self.partners(p), [])
        self.assertEqual(self.news("cw_hod_b")["inbox"], before + 1)
        self.assertGreaterEqual(self.get("cw_hod_b", "/dashboard")["pending"]["cowork"], 1)
        offer = self.ok("cw_hod_a", "/cowork/invite",
                        {"project_id": p["id"], "dept_id": self.b["id"]})       # asking again changes nothing
        item = self.item("cw_hod_b", p, self.b)
        self.assertEqual(offer["id"], item["id"])
        self.assertEqual((item["can_decide"], item["can_withdraw"]), (True, False))
        self.assertEqual((offer["can_decide"], offer["can_withdraw"]), (False, True))
        # only the invited side answers; others cannot even tell it exists
        for who, code in (("cw_hod_a", 404), ("cw_hod_b2", 404), ("cw_emp_b", 403)):
            self.assertEqual(self.decide(who, item).status_code, code, who)
        self.assertNotIn(item["id"], [x["id"] for x in self.get("cw_hod_b2", "/cowork/requests")])
        self.assertEqual(self.decide("cw_hod_b", item, level="confidential").status_code, 400)

        self.assertEqual(self.decide("cw_hod_b", item).status_code, 200)
        self.assertEqual(self.partners(p), [self.b["id"]])
        self.assertEqual(self.decide("cw_hod_b", item).status_code, 409)
        self.assertEqual(self.news("cw_hod_b")["inbox"], before)
        self.assertEqual(self.news("cw_hod_a")["cowork"], 1)
        self.assertEqual(self.news("cw_hod_b")["cowork"], 0)                    # they answered it themselves
        # joining by itself shares nothing that was not marked for partners
        self.assertEqual(self.status("cw_emp_b", question), "restricted")

    def test_documents_offered_with_an_invitation_arrive_only_when_it_is_accepted(self):
        question = "Gneiss foliation azimuth register"
        p = self.project("CW Gneiss")
        self.upload("cw_hod_a", self.a, p, f"{question} of the ridge.", "gneiss.txt")
        self.seen_all("cw_hod_a", "cw_hod_b", "cw_emp_b")
        self.ok("cw_hod_a", "/cowork/invite", {"project_id": p["id"], "dept_id": self.b["id"],
                                               "offer_level": "internal", "message": "Join the ridge survey"})
        self.assertEqual(self.status("cw_emp_b", question), "restricted")
        self.assertEqual(self.decide("cw_hod_b", self.item("cw_hod_b", p, self.b)).status_code, 200)
        self.assertEqual(self.status("cw_emp_b", question), "answered")
        self.assertEqual((self.news("cw_hod_b")["grants"], self.news("cw_hod_a")["grants"]), (0, 0))
        self.assertEqual(self.news("cw_emp_b")["grants"], 1)                    # the people who can now read are told
        self.assertEqual(self.news("cw_emp_b")["cowork"], 0)

    def test_the_documents_list_shows_what_other_departments_shared_and_only_that(self):
        p = self.project("CW Karst", who="hq", participant_dept_ids=[self.b["id"]])
        self.upload("cw_hod_b", self.b, p, "Sinkhole depth tally of the plateau.", "sinkholes.txt")
        theirs = lambda who: {d["filename"]: d for d in self.get(who, "/documents/shared")
                              if d["project_id"] == p["id"]}
        self.assertEqual(theirs("cw_hod_a"), {})              # on the project, but nothing shared yet
        given = self.grant("cw_hod_b", self.b, "dept", self.a["id"], p)
        for who in ("cw_hod_a", "cw_emp_a"):
            doc = theirs(who)["sinkholes.txt"]
            self.assertEqual((doc["project"], doc["department"], doc["level"]),
                             ("CW Karst", "Cowork Lab South / CW Water", "internal"), who)
            self.assertEqual(self.call(who, "GET", f"/documents/{doc['id']}/view").status_code, 200)
        self.assertEqual(theirs("cw_hod_b"), {})              # their own: listed with their department instead
        self.assertEqual(theirs("cw_hod_b2"), {})             # not theirs to see
        self.assertEqual(self.get("hq", "/documents/shared"), [])
        self.ok("cw_hod_b", f"/grants/{given['id']}/revoke", None)
        self.assertEqual(theirs("cw_hod_a"), {})
        self.assertEqual(self.c.get("/documents/shared").status_code, 401)

    def test_vyoma_lists_what_is_shared_and_only_that(self):
        p = self.project("CW Loess", who="hq", participant_dept_ids=[self.b["id"]])
        self.upload("cw_hod_b", self.b, p, "Windblown silt grain size sheet.", "loess.txt")
        ask = lambda who, q="list the documents shared with me": self.ok(who, "/chat", {"message": q})
        self.assertNotIn("loess.txt", ask("cw_hod_a")["answer"])                    # nothing given yet
        given = self.grant("cw_hod_b", self.b, "dept", self.a["id"], p)
        for who in ("cw_hod_a", "cw_emp_a"):
            r = ask(who, "list the documents shared by cw water for the CW Loess project")
            self.assertEqual((r["status"], r["restricted"]), ("listing", None), r)
            self.assertIn("loess.txt, from Cowork Lab South / CW Water", r["answer"])
            self.assertEqual([c["filename"] for c in r["citations"]], ["loess.txt"])
            self.assertEqual(self.call(who, "GET", f"/documents/{r['citations'][0]['document_id']}/view").status_code, 200)
        again = self.get("cw_emp_a", f"/chat/sessions/{r['session_id']}")[-1]
        self.assertEqual((again["status"], again["citations"][0]["filename"]), ("listing", "loess.txt"))
        for who in ("cw_hod_b", "cw_hod_b2", "hq"):                                  # their own, a stranger, HQ
            self.assertNotIn("loess.txt", ask(who)["answer"], who)
        self.assertEqual(ask("cw_hod_a", "Windblown silt grain size sheet")["status"], "answered")
        self.ok("cw_hod_b", f"/grants/{given['id']}/revoke", None)
        r = ask("cw_hod_a", "list the documents shared by cw water for the CW Loess project")
        self.assertNotIn("loess.txt", r["answer"] + str(r["citations"]))

    def test_a_project_question_also_draws_on_what_partners_shared(self):
        p = self.project("CW Esker", who="hq", participant_dept_ids=[self.b["id"]])
        question = "What is the CW Esker project about?"
        for i in range(6):
            self.upload("cw_hod_a", self.a, p, f"What the CW Esker project is about, part {i}.", f"esker{i}.txt")
        self.upload("cw_hod_b", self.b, p, "The CW Esker project: pebble lithology tallies, sieve mesh sizes, clast "
                    "roundness classes, matrix colour, boulder counts and trench logs.", "pebbles.txt")
        cited = lambda: {c["filename"] for c in self.ok("cw_hod_a", "/chat", {"message": question})["citations"]}
        self.assertNotIn("pebbles.txt", cited())                                    # not shared yet
        given = self.grant("cw_hod_b", self.b, "dept", self.a["id"], p)
        # "what is it about" reads every file of the project the asker may read, the partner's shared one included
        self.assertIn("pebbles.txt", cited())
        with mock.patch.object(chat_service.summaries, "kind", return_value=None):  # the ordinary passage search
            with mock.patch.object(chat_service, "OTHER_DEPTS", 0):
                self.assertNotIn("pebbles.txt", cited())          # outranked by the asker's own department's files
            found = cited()
        self.assertIn("pebbles.txt", found)
        self.assertTrue(any(name.startswith("esker") for name in found))
        self.ok("cw_hod_b", f"/grants/{given['id']}/revoke", None)
        self.assertNotIn("pebbles.txt", cited())

    def test_declined_and_withdrawn_invitations_add_nobody(self):
        p = self.project("CW Shale")
        self.seen_all("cw_hod_a", "cw_hod_b")
        self.ok("cw_hod_a", "/cowork/invite", {"project_id": p["id"], "dept_id": self.b["id"]})
        no = self.decide("cw_hod_b", self.item("cw_hod_b", p, self.b), False, note="No capacity this year")
        self.assertEqual((no.status_code, no.json()["status"]), (200, "declined"))
        self.assertEqual(self.news("cw_hod_a")["cowork"], 1)
        again = self.ok("cw_hod_a", "/cowork/invite", {"project_id": p["id"], "dept_id": self.b["id"]})
        self.assertEqual(self.call("cw_hod_b", "POST", f"/cowork/requests/{again['id']}/withdraw").status_code, 404)
        self.ok("cw_hod_a", f"/cowork/requests/{again['id']}/withdraw", None)
        self.assertEqual(self.decide("cw_hod_b", again).status_code, 409)
        self.assertEqual(self.partners(p), [])

    def test_asking_to_join_works_only_for_open_projects_and_reveals_no_more_than_the_summary(self):
        question = "Aquifer drawdown pumping diary"
        p = self.project("CW Aquifer", description="Secret internal description")
        self.upload("cw_hod_a", self.a, p, f"{question} of well seven.", "aquifer.txt")
        join = {"project_id": p["id"], "dept_id": self.b["id"], "message": "We model the same wells"}
        self.assertEqual(self.call("cw_hod_b", "POST", "/cowork/request", join).status_code, 404)    # not open
        self.assertNotIn(p["id"], [x["id"] for x in self.get("cw_hod_b", "/cowork/open")])
        opening = f"/cowork/projects/{p['id']}"
        self.assertEqual(self.call("cw_hod_b", "PUT", opening, {"open": True, "summary": "x"}).status_code, 403)
        self.assertEqual(self.call("cw_hod_a", "PUT", opening, {"open": True}).status_code, 422)
        self.ok("cw_hod_a", opening, {"open": True, "summary": "Groundwater behaviour near the quarry"}, "PUT")

        listed = next(x for x in self.get("cw_hod_b", "/cowork/open") if x["id"] == p["id"])
        self.assertEqual(set(listed), {"id", "name", "owner", "owner_dept_id", "summary", "waiting"})
        self.assertNotIn("Secret internal description", str(listed))
        self.assertNotIn(p["id"], [x["id"] for x in self.get("cw_hod_a", "/cowork/open")])      # their own
        self.assertEqual(self.call("cw_emp_b", "GET", "/cowork/open").status_code, 403)
        self.assertNotIn(p["id"], [x["id"] for x in self.get("cw_hod_b", "/projects")])
        self.assertEqual(self.call("cw_hod_b2", "POST", "/cowork/request", join).status_code, 403)  # not their dept

        self.seen_all("cw_hod_a", "cw_hod_b", "cw_emp_b")
        before = self.news("cw_hod_a")["inbox"]
        item = self.ok("cw_hod_b", "/cowork/request", join)
        self.assertEqual(self.ok("cw_hod_b", "/cowork/request", join)["id"], item["id"])
        self.assertEqual(self.news("cw_hod_a")["inbox"], before + 1)
        waiting = next(x for x in self.get("cw_hod_b", "/cowork/open") if x["id"] == p["id"])["waiting"]
        self.assertEqual(waiting, [self.b["id"]])
        self.assertEqual(self.call("cw_hod_a", "POST", "/cowork/invite",
                                   {"project_id": p["id"], "dept_id": self.b["id"]}).status_code, 409)
        self.assertEqual(self.decide("cw_hod_b", item).status_code, 404)                           # cannot self-approve
        self.assertEqual(self.status("cw_emp_b", question), "restricted")
        done = self.decide("cw_hod_a", item, level="internal")
        self.assertEqual(done.status_code, 200, done.text)
        self.assertEqual(done.json()["offer_level"], "internal")
        self.assertEqual(self.status("cw_emp_b", question), "answered")
        self.assertEqual((self.news("cw_hod_b")["cowork"], self.news("cw_hod_b")["grants"]), (1, 0))
        self.assertNotIn(p["id"], [x["id"] for x in self.get("cw_hod_b", "/cowork/open")])

    def test_someone_who_manages_both_sides_adds_the_partner_at_once(self):
        p = self.project("CW Delta", who="cw_dir_s", dept=self.b)
        self.seen_all("cw_hod_b", "cw_hod_b2", "cw_dir_s")
        added = self.ok("cw_dir_s", f"/projects/{p['id']}/partners", {"dept_id": self.b2["id"]})
        self.assertFalse(added["invited"])
        self.assertEqual(self.partners(p), [self.b2["id"]])
        self.assertEqual((self.news("cw_hod_b")["cowork"], self.news("cw_hod_b2")["cowork"]), (1, 1))
        self.assertEqual(self.news("cw_dir_s")["cowork"], 0)

    def test_a_new_project_invites_partners_the_creator_does_not_manage(self):
        p = self.project("CW Estuary", participant_dept_ids=[self.b["id"]])
        self.assertEqual((p["participant_dept_ids"], p["invited_dept_ids"]), ([], [self.b["id"]]))
        self.assertEqual(self.item("cw_hod_b", p, self.b)["status"], "open")
        both = self.project("CW Lagoon", who="hq", participant_dept_ids=[self.b["id"]])
        self.assertEqual((both["participant_dept_ids"], both["invited_dept_ids"]), ([self.b["id"]], []))

    def test_ending_co_working_takes_every_access_with_it(self):
        question = "Travertine terrace growth almanac"
        theirs = "Spillway turbulence gauging notebook"
        p = self.project("CW Travertine", who="hq", participant_dept_ids=[self.b["id"]])
        self.upload("cw_hod_a", self.a, p, f"{question} of the spring.", "travertine.txt")
        self.upload("cw_hod_b", self.b, p, f"{theirs} of the weir.", "spillway.txt")
        given = [self.grant("cw_hod_a", self.a, "dept", self.b["id"], p),
                 self.grant("cw_hod_a", self.a, "user", self.ids["cw_emp_b"], p),
                 self.grant("cw_hod_a", self.a, "branch", self.south["id"], p),
                 self.grant("cw_hod_b", self.b, "dept", self.a["id"], p)]
        general = self.ok("cw_hod_a", "/grants", {"grantor_dept_id": self.a["id"], "grantee_type": "dept",
                                                  "grantee_id": self.b2["id"], "max_level": "public"})
        asked = self.ok("cw_emp_b", "/access-requests/project",
                        {"project_id": p["id"], "dept_id": self.a["id"], "reason": "Confidential tables"})
        self.assertEqual(self.status("cw_emp_b", question), "answered")
        self.assertEqual(self.status("cw_emp_a", theirs), "answered")
        self.seen_all("cw_hod_a", "cw_hod_b", "cw_emp_b")

        end = f"/projects/{p['id']}/partners/{self.b['id']}"
        self.assertEqual(self.call("cw_hod_b2", "DELETE", end).status_code, 403)
        self.assertEqual(self.call("cw_hod_b", "DELETE", end).status_code, 204)             # the partner may leave
        states = {g["id"]: g["status"] for g in self.get("hq", "/grants")}
        self.assertEqual([states[g["id"]] for g in given], ["revoked"] * 4)
        self.assertEqual(states[general["id"]], "active")                    # sharing unrelated to the project stays
        self.ok("cw_hod_a", f"/grants/{general['id']}/revoke", None)
        self.assertEqual(self.status("cw_emp_b", question), "restricted")
        self.assertEqual(self.status("cw_emp_a", theirs), "restricted")
        request = next(x for x in self.get("cw_emp_b", "/access-requests?box=mine") if x["id"] == asked["id"])
        self.assertEqual((request["status"], request["decision_note"]), ("denied", "The co-working ended"))
        owner = self.news("cw_hod_a")
        self.assertEqual((owner["cowork"], owner["grants"]), (1, 0))         # told once
        self.assertEqual(self.news("cw_hod_b")["cowork"], 0)
        self.assertIn("ended", [x["status"] for x in self.get("cw_hod_a", "/cowork/requests")
                                if x["project_id"] == p["id"]])
        self.assertEqual(self.call("cw_hod_a", "DELETE", end).status_code, 404)

    def test_a_unit_wide_project_grant_stays_while_the_unit_is_still_on_the_project(self):
        p = self.project("CW Moraine", who="hq", participant_dept_ids=[self.b["id"], self.b2["id"]])
        wide = self.grant("cw_hod_a", self.a, "branch", self.south["id"], p)
        state = lambda: next(g["status"] for g in self.get("hq", "/grants") if g["id"] == wide["id"])
        self.ok("cw_hod_a", f"/projects/{p['id']}/partners/{self.b['id']}", None, "DELETE")
        self.assertEqual(state(), "active")
        self.ok("cw_hod_a", f"/projects/{p['id']}/partners/{self.b2['id']}", None, "DELETE")
        self.assertEqual(state(), "revoked")


if __name__ == "__main__":
    unittest.main()
