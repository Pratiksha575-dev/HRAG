"""Phase 4: grants API and access requests, verified end to end through /chat (fake embedder + fake LLM)."""
import io
import time
import unittest
from datetime import datetime, timedelta, timezone

try:
    from dbsetup import PW
except ImportError:
    from tests.dbsetup import PW

from fastapi.testclient import TestClient  # noqa: E402

from app import cli, db  # noqa: E402
from app.main import create_app  # noqa: E402

Q_FUM = "Fumarole telemetry calibration schedule geyser field"
Q_VAULT = "Sapphire lagoon vault budget"
Q_TIDAL = "Tidal turbine mooring inspection checklist beta site"
Q_WIND = "Wind farm blade pitch calibration manual"
Q_COBALT = "Cobalt battery recycling pilot memo"
Q_OCELOT = "Ocelot sanctuary acquisition price"


class GrantsApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = TestClient(create_app())
        cls.c = cls.ctx.__enter__()
        with db.connection() as conn:
            cli.bootstrap_hq(conn, "hq", PW)
        cls.hq = cls.login("hq")
        mk = lambda path, body: cls.post(cls.hq, path, body).json()
        cls.bR = mk("/org/branches", {"name": "Grant Branch R"})
        cls.bS = mk("/org/branches", {"name": "Grant Branch S"})
        cls.dRh = mk("/org/departments", {"branch_id": cls.bR["id"], "name": "Health"})
        cls.dRe = mk("/org/departments", {"branch_id": cls.bR["id"], "name": "Energy"})
        cls.dSh = mk("/org/departments", {"branch_id": cls.bS["id"], "name": "Health"})
        users = [("g_dirR", "director", {"branch_id": cls.bR["id"]}), ("g_dirS", "director", {"branch_id": cls.bS["id"]}),
                 ("g_hodRh", "hod", {"dept_id": cls.dRh["id"]}), ("g_hodRe", "hod", {"dept_id": cls.dRe["id"]}),
                 ("g_hodSh", "hod", {"dept_id": cls.dSh["id"]}),
                 ("g_empRh", "employee", {"dept_id": cls.dRh["id"]}), ("g_empRe", "employee", {"dept_id": cls.dRe["id"]}),
                 ("g_empSh", "employee", {"dept_id": cls.dSh["id"]}), ("g_empSh2", "employee", {"dept_id": cls.dSh["id"]})]
        for n, role, kw in users:
            assert cls.post(cls.hq, "/org/users", {"username": n, "password": PW, "role": role, **kw}).status_code == 201
        cls.tok = {n: cls.login(n) for n, _, _ in users}
        cls.tok["hq"] = cls.hq
        up = cls.upload
        up("g_hodRe", cls.dRe, "Fumarole telemetry calibration schedule for the Reykjanes geyser field.", "fum.txt")
        up("g_hodRe", cls.dRe, "Sapphire lagoon vault budget is 5551212 dollars awarded to Lava Works.", "vault.txt",
           default_level="confidential")
        up("g_hodRe", cls.dRe, "Cobalt battery recycling pilot memo.", "cobalt.txt", shareable="false")
        cls.proj = cls.post(cls.tok["g_hodRe"], "/projects", {"name": "Beta", "owner_dept_id": cls.dRe["id"]}).json()
        cls.projH = cls.post(cls.tok["g_hodRh"], "/projects", {"name": "Hproj", "owner_dept_id": cls.dRh["id"]}).json()
        up("g_hodRe", cls.dRe, "Tidal turbine mooring inspection checklist for the beta site.", "tidal.txt", project_id=cls.proj["id"])
        up("g_hodRe", cls.dRe, "Wind farm blade pitch calibration manual.", "wind.txt")
        up("g_hodRh", cls.dRh, "Ocelot sanctuary acquisition price is 4440001 dollars.", "ocelot.txt", default_level="confidential")

    @classmethod
    def tearDownClass(cls):
        cls.ctx.__exit__(None, None, None)

    # ----- helpers
    @classmethod
    def h(cls, u):
        return {"Authorization": f"Bearer {cls.tok[u]}"}

    @classmethod
    def login(cls, u):
        r = cls.c.post("/auth/login", json={"username": u, "password": PW})
        assert r.status_code == 200, r.text
        return r.json()["access_token"]

    @classmethod
    def post(cls, tok, path, body):
        return cls.c.post(path, json=body, headers={"Authorization": f"Bearer {tok}"})

    @classmethod
    def upload(cls, user, dept, text, name, **form):
        data = {"dept_id": dept["id"], **{k: str(v) for k, v in form.items()}}
        r = cls.c.post("/documents", data=data, files={"file": (name, io.BytesIO(text.encode()))}, headers=cls.h(user))
        assert r.status_code == 201, r.text

    def api(self, user, method, path, body=None):
        return self.c.request(method, path, json=body, headers=self.h(user))

    def ask(self, user, q):
        r = self.api(user, "POST", "/chat", {"message": q})
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def status(self, user, q):
        return self.ask(user, q)["status"]

    def grant(self, by="g_hodRe", frm=None, to=("dept", None), **kw):
        body = {"grantor_dept_id": (frm or self.dRe)["id"], "grantee_type": to[0],
                "grantee_id": to[1] or self.dSh["id"], **kw}
        return self.api(by, "POST", "/grants", body)

    def revoke(self, gid, by="g_hodRe"):
        return self.api(by, "POST", f"/grants/{gid}/revoke")

    # ----- grants: authority and validation
    def test_create_authority(self):
        ok = []
        self.assertEqual(self.grant(by="g_empRe").status_code, 403)
        self.assertEqual(self.grant(by="g_hodRh").status_code, 403)          # another dept's HOD
        self.assertEqual(self.grant(by="g_dirS").status_code, 403)           # another branch's Director
        for u in ("g_hodRe", "g_dirR", "hq"):
            r = self.grant(by=u)
            self.assertEqual(r.status_code, 201, (u, r.text))
            ok.append(r.json()["id"])
        for gid in ok:
            self.revoke(gid, by="hq")

    def test_validation(self):
        self.assertEqual(self.grant(to=("dept", self.dRe["id"])).status_code, 400)        # to itself
        self.assertEqual(self.grant(to=("dept", "00000000-0000-0000-0000-000000000000")).status_code, 404)
        self.assertEqual(self.grant(project_id=self.projH["id"]).status_code, 400)          # not Energy's project
        past = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
        self.assertEqual(self.grant(expires_at=past).status_code, 422)
        self.assertEqual(self.grant(max_level="secret").status_code, 422)
        self.assertEqual(self.api("g_hodRe", "POST", f"/grants/{self.dRe['id']}/revoke").status_code, 404)

    # ----- grants: effect on /chat
    def test_grant_then_revoke_applies_on_next_query(self):
        self.assertEqual(self.status("g_empSh", Q_FUM), "restricted")
        g = self.grant(max_level="internal")
        self.assertEqual(g.status_code, 201, g.text)
        gid = g.json()["id"]
        self.assertEqual((g.json()["status"], g.json()["grantee"], g.json()["grantor"]),
                         ("active", "Grant Branch S / Health", "Grant Branch R / Energy"))
        try:
            self.assertEqual(self.status("g_empSh", Q_FUM), "answered")
            self.assertEqual(self.status("g_empSh2", Q_FUM), "answered")       # whole grantee department
            self.assertEqual(self.status("g_empSh", Q_COBALT), "restricted")    # dept-only is never shared
            self.assertEqual(self.status("g_empSh", Q_VAULT), "restricted")     # above the level cap
        finally:
            r = self.revoke(gid)
        self.assertEqual((r.status_code, r.json()["status"]), (200, "revoked"))
        self.assertEqual(self.status("g_empSh", Q_FUM), "restricted")
        self.assertEqual(self.revoke(gid).status_code, 409)
        self.assertEqual(self.revoke(gid, by="g_hodRh").status_code, 403)

    def test_grantee_cannot_revoke(self):
        gid = self.grant().json()["id"]
        try:
            self.assertEqual(self.revoke(gid, by="g_hodSh").status_code, 403)
            self.assertEqual(self.status("g_empSh", Q_FUM), "answered")
        finally:
            self.revoke(gid)

    def test_expiry_applies_without_any_action(self):
        exp = (datetime.now(timezone.utc) + timedelta(seconds=2)).isoformat()
        gid = self.grant(expires_at=exp).json()["id"]
        try:
            self.assertEqual(self.status("g_empSh", Q_FUM), "answered")
            time.sleep(2.6)
            self.assertEqual(self.status("g_empSh", Q_FUM), "restricted")
            listed = {g["id"]: g for g in self.api("g_hodRe", "GET", "/grants").json()}
            self.assertEqual(listed[gid]["status"], "expired")
            self.assertNotIn(gid, {g["id"] for g in self.api("g_hodRe", "GET", "/grants?active_only=true").json()})
        finally:
            self.revoke(gid)

    def test_project_limited_and_level_capped(self):
        gid = self.grant(project_id=self.proj["id"]).json()["id"]
        try:
            self.assertEqual(self.status("g_empSh", Q_TIDAL), "answered")
            self.assertEqual(self.status("g_empSh", Q_WIND), "restricted")      # other project / none
            self.assertEqual(self.status("g_empSh", Q_FUM), "restricted")
        finally:
            self.revoke(gid)
        gid = self.grant(max_level="confidential").json()["id"]
        try:
            self.assertEqual(self.status("g_empSh", Q_VAULT), "answered")       # owner chose confidential
            self.assertEqual(self.status("g_empSh", Q_COBALT), "restricted")    # but dept-only never
        finally:
            self.revoke(gid)

    def test_branch_grant_reaches_siblings_but_not_the_grantors_own_dept(self):
        gid = self.grant(to=("branch", self.bR["id"]), max_level="confidential").json()["id"]
        try:
            self.assertEqual(self.status("g_empRh", Q_VAULT), "answered")       # sibling dept, same branch
            self.assertEqual(self.status("g_empRe", Q_VAULT), "restricted")     # grantor's own employee: no lift
            self.assertEqual(self.status("g_empSh", Q_VAULT), "restricted")     # other branch
        finally:
            self.revoke(gid)
        self.assertEqual(self.status("g_empRh", Q_VAULT), "restricted")

    def test_listing_is_scoped(self):
        gid = self.grant().json()["id"]
        try:
            ids = lambda u: {g["id"] for g in self.api(u, "GET", "/grants").json()}
            for u in ("g_hodRe", "g_hodSh", "g_dirR", "g_dirS", "hq"):
                self.assertIn(gid, ids(u), u)
            self.assertNotIn(gid, ids("g_hodRh"))
            self.assertEqual(self.api("g_empSh", "GET", "/grants").status_code, 403)
        finally:
            self.revoke(gid)

    # ----- access requests
    def request_for(self, user, q):
        r = self.ask(user, q)
        self.assertEqual(r["status"], "restricted", r)
        return r["message_id"]

    def test_full_flow_request_approve_use_revoke(self):
        mid = self.request_for("g_empSh", Q_FUM)
        r = self.api("g_empSh", "POST", "/access-requests", {"message_id": mid})
        self.assertEqual(r.status_code, 201, r.text)
        reqs = r.json()
        self.assertEqual(len(reqs), 1)
        rid = reqs[0]["id"]
        self.assertEqual((reqs[0]["status"], reqs[0]["target"]), ("open", "Grant Branch R / Energy"))
        self.assertNotIn("target_dept_id", reqs[0])                           # the client never gets dept ids
        self.assertNotIn("requester", reqs[0])
        again = self.api("g_empSh", "POST", "/access-requests", {"message_id": mid}).json()
        self.assertEqual(again[0]["id"], rid)                                 # no duplicates
        inbox = lambda u: {x["id"]: x for x in self.api(u, "GET", "/access-requests?box=inbox").json()}
        self.assertIn(rid, inbox("g_hodRe"))
        self.assertEqual(inbox("g_hodRe")[rid]["requester"], "g_empSh")
        self.assertEqual(inbox("g_hodRe")[rid]["question"], Q_FUM)
        self.assertIn(rid, inbox("g_dirR"))
        self.assertIn(rid, inbox("hq"))
        self.assertNotIn(rid, inbox("g_hodRh"))
        self.assertNotIn(rid, inbox("g_dirS"))
        self.assertEqual(self.api("g_empSh", "GET", "/access-requests?box=inbox").status_code, 403)
        self.assertIn(rid, {x["id"] for x in self.api("g_empSh", "GET", "/access-requests").json()})
        self.assertNotIn(rid, {x["id"] for x in self.api("g_empSh2", "GET", "/access-requests").json()})
        # only the target department's authority can decide
        for u in ("g_hodRh", "g_hodSh", "g_dirS", "g_empSh"):
            self.assertIn(self.api(u, "POST", f"/access-requests/{rid}/decide", {"approve": True}).status_code, (403, 404), u)
        self.assertEqual(self.status("g_empSh", Q_FUM), "restricted")         # nothing changed
        d = self.api("g_hodRe", "POST", f"/access-requests/{rid}/decide", {"approve": True, "max_level": "internal"})
        self.assertEqual(d.status_code, 200, d.text)
        self.assertEqual((d.json()["status"], d.json()["effect"]), ("approved", "grant_to_dept"))
        gid = d.json()["grant_id"]
        try:
            self.assertEqual(self.status("g_empSh", Q_FUM), "answered")
            self.assertEqual(self.status("g_empSh2", Q_FUM), "answered")
            self.assertEqual(self.api("g_hodRe", "POST", f"/access-requests/{rid}/decide", {"approve": False}).status_code, 409)
        finally:
            self.revoke(gid)
        self.assertEqual(self.status("g_empSh", Q_FUM), "restricted")
        with db.connection() as conn:
            acts = {r["action"] for r in conn.execute("SELECT action FROM audit_log").fetchall()}
        self.assertTrue({"access_request_create", "access_request_decide", "grant_create", "grant_revoke"} <= acts)

    def test_deny_creates_no_grant(self):
        mid = self.request_for("g_empSh2", Q_FUM)
        rid = self.api("g_empSh2", "POST", "/access-requests", {"message_id": mid}).json()[0]["id"]
        d = self.api("g_hodRe", "POST", f"/access-requests/{rid}/decide", {"approve": False, "note": "not now"})
        self.assertEqual((d.status_code, d.json()["status"], d.json()["grant_id"], d.json()["effect"]),
                         (200, "denied", None, None))
        self.assertEqual(self.status("g_empSh2", Q_FUM), "restricted")
        mine = {x["id"]: x for x in self.api("g_empSh2", "GET", "/access-requests").json()}
        self.assertEqual((mine[rid]["status"], mine[rid]["decision_note"]), ("denied", "not now"))
        # a denied request can be raised again
        mid2 = self.request_for("g_empSh2", Q_FUM)
        self.assertNotEqual(self.api("g_empSh2", "POST", "/access-requests", {"message_id": mid2}).json()[0]["id"], rid)

    def test_request_creation_guards(self):
        mid = self.request_for("g_empSh", Q_FUM)
        self.assertEqual(self.api("g_empSh2", "POST", "/access-requests", {"message_id": mid}).status_code, 404)  # not theirs
        self.assertEqual(self.api("g_empSh", "POST", "/access-requests",
                                  {"message_id": "00000000-0000-0000-0000-000000000000"}).status_code, 404)
        ok = self.ask("g_hodRe", Q_FUM)                                         # an answered (not restricted) reply
        self.assertEqual(ok["status"], "answered")
        self.assertEqual(self.api("g_hodRe", "POST", "/access-requests", {"message_id": ok["message_id"]}).status_code, 400)
        self.assertEqual(self.api("g_empSh", "POST", "/access-requests", {"message_id": mid, "target_dept_id": self.dRh["id"]}).status_code, 201)
        got = self.api("g_empSh", "GET", "/access-requests").json()
        self.assertTrue(all(x["target"] == "Grant Branch R / Energy" for x in got))   # extra field was ignored

    def test_approval_with_bad_project_changes_nothing(self):
        mid = self.request_for("g_empSh", Q_FUM)
        rid = self.api("g_empSh", "POST", "/access-requests", {"message_id": mid}).json()[0]["id"]
        bad = self.api("g_hodRe", "POST", f"/access-requests/{rid}/decide", {"approve": True, "project_id": self.projH["id"]})
        self.assertEqual(bad.status_code, 400)
        still = {x["id"]: x for x in self.api("g_hodRe", "GET", "/access-requests?box=inbox&status=open").json()}
        self.assertIn(rid, still)
        self.assertEqual(self.status("g_empSh", Q_FUM), "restricted")
        self.api("g_hodRe", "POST", f"/access-requests/{rid}/decide", {"approve": False})

    def test_same_department_request_raises_clearance_not_a_grant(self):
        self.assertEqual(self.status("g_empRh", Q_OCELOT), "restricted")
        mid = self.request_for("g_empRh", Q_OCELOT)
        reqs = self.api("g_empRh", "POST", "/access-requests", {"message_id": mid}).json()
        rid = next(x["id"] for x in reqs if x["target"] == "Grant Branch R / Health")   # not by position
        d = self.api("g_hodRh", "POST", f"/access-requests/{rid}/decide", {"approve": True})
        self.assertEqual(d.status_code, 200, d.text)
        self.assertEqual((d.json()["effect"], d.json()["grant_id"]), ("clearance_raised", None))
        try:
            self.assertEqual(self.status("g_empRh", Q_OCELOT), "answered")
        finally:
            uid = next(u["id"] for u in self.api("hq", "GET", "/org/users").json() if u["username"] == "g_empRh")
            self.api("g_hodRh", "PATCH", f"/org/users/{uid}/clearance", {"clearance": None})
        self.assertEqual(self.status("g_empRh", Q_OCELOT), "restricted")

    def test_director_request_creates_a_branch_grant(self):
        self.assertEqual(self.status("g_dirS", Q_FUM), "restricted")
        mid = self.request_for("g_dirS", Q_FUM)
        rid = self.api("g_dirS", "POST", "/access-requests", {"message_id": mid}).json()[0]["id"]
        d = self.api("g_hodRe", "POST", f"/access-requests/{rid}/decide", {"approve": True})
        self.assertEqual(d.json()["effect"], "grant_to_branch", d.text)
        try:
            self.assertEqual(self.status("g_dirS", Q_FUM), "answered")
            self.assertEqual(self.status("g_empSh", Q_FUM), "answered")         # whole branch S
        finally:
            self.revoke(d.json()["grant_id"])
        self.assertEqual(self.status("g_dirS", Q_FUM), "restricted")


if __name__ == "__main__":
    unittest.main()
