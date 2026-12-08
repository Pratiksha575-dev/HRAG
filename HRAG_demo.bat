@echo off
rem HRAG demo: fills a running HRAG that holds the NIART sample with questions, access requests, grants and co-working.
rem Some are finished, others are left waiting. You show all of it with TWO sign-ins: head.cai.ml and dg.niart.
rem Start Ollama and start_backend.bat first, then double-click this file. Running it again does not repeat things.
setlocal
set "PY="
for %%P in ("%~dp0." "%~dp0.." "%~dp0HRAG_project" "C:\HRAG\HRAG_project" "C:\Projects\HRAG_project") do if not defined PY if exist "%%~fP\.venv\Scripts\python.exe" set "PY=%%~fP\.venv\Scripts\python.exe"
if not defined PY set "PY=python"
"%PY%" -c "import sys; exec(compile(open(sys.argv[1], encoding='utf-8').read().split('\n#PY#\n', 1)[1], 'HRAG_demo', 'exec'))" "%~f0"
set "CODE=%errorlevel%"
if not defined HRAG_NOPAUSE pause
exit /b %CODE%
#PY#
import getpass
import http.client
import json
import os
import ssl
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit


class Stop(Exception):
    """Nothing more can be done: say why."""


class Refused(Exception):
    def __init__(self, status, detail):
        super().__init__(f"{status}: {detail}")
        self.status, self.detail = status, detail


class Server:
    def __init__(self, url):
        self.url = url.rstrip("/")
        self.parts = urlsplit(self.url)

    def call(self, method, path, body=None, token=None):
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = "Bearer " + token
        host, port = self.parts.hostname, self.parts.port
        if self.parts.scheme == "https":
            context = (ssl._create_unverified_context() if host in ("localhost", "127.0.0.1")
                       else ssl.create_default_context())
            conn = http.client.HTTPSConnection(host, port, timeout=600, context=context)
        else:
            conn = http.client.HTTPConnection(host, port, timeout=600)
        try:
            conn.request(method, path, None if body is None else json.dumps(body), headers)
            reply = conn.getresponse()
            data = reply.read()
        except (OSError, http.client.HTTPException) as e:
            raise Stop(f"the server at {self.url} did not answer ({e}). Is start_backend.bat running?")
        finally:
            conn.close()
        out = json.loads(data) if data else None
        if reply.status >= 400:
            raise Refused(reply.status, out.get("detail") if isinstance(out, dict) else out)
        return out


class Person:
    def __init__(self, server, name, password):
        self.server, self.name = server, name
        try:
            out = server.call("POST", "/auth/login", {"username": name, "password": password})
        except Refused as e:
            raise Stop(f"could not sign in as {name} ({e.detail}). This demo needs the NIART sample loaded with one "
                       "password for all accounts (see docs\\NIART_TESTS.md).")
        self.token, self.me = out["access_token"], out["user"]
        if self.me.get("must_change_password"):
            raise Stop(f"{name} still has a temporary password. Load the sample without --require-change.")

    def get(self, path):
        return self.server.call("GET", path, token=self.token)

    def post(self, path, body=None):
        return self.server.call("POST", path, body or {}, token=self.token)

    def put(self, path, body):
        return self.server.call("PUT", path, body, token=self.token)

    @property
    def dept(self):
        return self.me["dept_id"]

    def project(self, name):
        for p in self.get("/projects"):
            if p["name"] == name:
                return p["id"]
        raise Stop(f"{self.name} does not see the project '{name}'. Is the NIART sample loaded?")


def say(text=""):
    print(text, flush=True)


def ask(person, question):
    say(f'   {person.name} asks: "{question}"')
    say("      ... waiting for VYOMA (the model can take a minute)")
    reply = person.post("/chat", {"message": question})
    names = ", ".join((reply.get("restricted") or {}).get("dept_names", []))
    say(f"      -> {reply['status']}" + (f"; restricted at {names}" if names else ""))
    return reply


def question_only(person, question):
    if any(s["title"] == question for s in person.get("/chat/sessions")):
        say(f'   {person.name} already asked: "{question}"')
    else:
        ask(person, question)


def access_request(person, question, owner, decision=None):
    """Ask, press 'Request access', and either leave it waiting (decision None) or let the owning head decide."""
    def mine():
        return [r for r in person.get("/access-requests?box=mine")
                if r["target"].endswith(" / " + owner.me["dept_name"]) and not r["project"]]

    earlier = mine()
    waiting = [r for r in earlier if r["status"] == "open"]
    if decision and any(r["status"] != "open" and r["question"] == question for r in earlier):
        say(f"   already done: {person.name}'s request to {owner.me['dept_name']} was decided")
        return
    if not waiting:
        reply = ask(person, question)
        if not reply.get("restricted"):
            say(f"      {person.name} can already read this (revoke the grant to show the request again)")
            return
        person.post("/access-requests", {"message_id": reply["message_id"]})
        waiting = [r for r in mine() if r["status"] == "open"]
        if not waiting:
            raise Refused("?", f"the reply did not point to {owner.me['dept_name']}")
        say(f"      {person.name} pressed Request access")
    if decision is None:
        say(f"      WAITING for {owner.name}")
        return
    owner.post(f"/access-requests/{waiting[0]['id']}/decide", decision)
    if decision["approve"]:
        say(f"      {owner.name} approved it (this person only, 30 days)")
        ask(person, question)
    else:
        say(f"      {owner.name} denied it: {decision['note']}")


def grant(giver, kind, receiver_id, receiver_name, project, revoke=False):
    rows = [g for g in giver.get("/grants")
            if g["grantor_dept_id"] == giver.dept and g["grantee_id"] == receiver_id and g["project"] == project]
    active = next((g for g in rows if g["status"] == "active"), None)
    if revoke and any(g["status"] == "revoked" for g in rows):
        say(f"   already done: the grant to {receiver_name} was given and revoked")
        return
    if not active:
        active = giver.post("/grants", {"grantor_dept_id": giver.dept, "grantee_type": kind,
                                        "grantee_id": receiver_id, "project_id": giver.project(project),
                                        "max_level": "internal"})
        say(f"   {giver.name} shared '{project}' with {receiver_name}")
    else:
        say(f"   already shared: '{project}' with {receiver_name}")
    if revoke:
        giver.post(f"/grants/{active['id']}/revoke")
        say(f"   {giver.name} revoked it again")


def invite(owner, invited, project, message, accept=False):
    found = [c for c in owner.get("/cowork/requests")
             if c["project"] == project and c["dept_id"] == invited.dept and c["kind"] != "end"]
    item = next((c for c in found if c["status"] == "open"), None)
    if any(c["status"] == "accepted" for c in found):
        say(f"   already done: {invited.me['dept_name']} co-works on '{project}'")
        return
    if not item:
        item = owner.post("/cowork/invite", {"project_id": owner.project(project), "dept_id": invited.dept,
                                             "message": message, "offer_level": "internal"})
        say(f"   {owner.name} invited {invited.me['dept_name']} to co-work on '{project}'")
    if accept:
        invited.post(f"/cowork/requests/{item['id']}/decide", {"accept": True, "note": "Glad to join"})
        say(f"   {invited.name} accepted")
    else:
        say(f"      WAITING for {invited.name}")


def open_to_cowork(owner, project, summary):
    pid = owner.project(project)
    if any(p["id"] == pid and p["open"] for p in owner.get("/cowork/projects")):
        say(f"   already open to co-working: '{project}'")
    else:
        owner.put(f"/cowork/projects/{pid}", {"open": True, "summary": summary})
        say(f"   {owner.name} opened '{project}' to co-working")
    return pid


def join(owner, asker, project, summary, message):
    pid = open_to_cowork(owner, project, summary)
    if any(c["project_id"] == pid and c["dept_id"] == asker.dept and c["status"] == "open"
           for c in asker.get("/cowork/requests")):
        say(f"      already asked; WAITING for {owner.name}")
        return
    try:
        asker.post("/cowork/request", {"project_id": pid, "dept_id": asker.dept, "message": message})
    except Refused as e:
        if e.status != 409:
            raise
        say(f"   already done: {asker.me['dept_name']} takes part in '{project}'")
        return
    say(f"   {asker.name} asked to join")
    say(f"      WAITING for {owner.name}")


def project_request(person, owner, project, reason):
    earlier = [r for r in person.get("/access-requests?box=mine") if r["project"] == project]
    if earlier:
        say(f"   already there: {person.name}'s request about '{project}' ({earlier[0]['status']})")
        return
    person.post("/access-requests/project", {"project_id": person.project(project), "dept_id": owner.dept,
                                             "reason": reason})
    say(f"   {person.name} asked {owner.me['dept_name']} for access to '{project}'")
    say(f"      WAITING for {owner.name}")


def account_request(head, username, full_name):
    if any(r["username"] == username for r in head.get("/account-requests")):
        say(f"   already there: the account request for {full_name}")
        return
    head.post("/account-requests", {"full_name": full_name, "designation": "Project Associate",
                                    "username": username, "role": "employee", "dept_id": head.dept,
                                    "note": "Joining the forecasting work"})
    say(f"   {head.name} asked headquarters for an account for {full_name}")
    say("      WAITING for headquarters")


STEPS = """HOW TO SHOW IT, WITH TWO SIGN-INS ONLY
   head.cai.ml   head of Machine Learning
   dg.niart      headquarters
Start the HRAG app twice and keep one window for each: then you never sign out.
When you approve an access request, press Decide..., set Max level to Confidential, then Approve.

A. AS head.cai.ml
 1. Chat > History: a normal answer, a confidential answer, "how many projects", the shared files.
 2. Chat > History > the TowerCell question: it says Restricted. Press Request access.
 3. Requests & grants > To decide:
      - access requests from sci.cai.dl and sci.cric.trials: approve one, deny the other
      - a request from sci.esrl.battery for the Grid Load Forecasting project only
      - an invitation to co-work on ElectroH2: accept it
      - another department asks to co-work on Grid Load Forecasting: approve it
    Below them: one request already approved and one already denied.
 4. Requests & grants > Co-working > Projects open to co-working elsewhere: SugarSmart > Ask to co-work.
 5. Requests & grants > My requests: MotorSense APPROVED, salary band DENIED, the others waiting.
 6. Requests & grants > Grants: Grid Load Forecasting shared (active) and another share REVOKED.

B. AS dg.niart
 7. Requests & grants > To decide: approve head.cai.ml's TowerCell and PickMate requests (Confidential),
    and the SugarSmart and SSE-Screen co-working requests.
 8. Administration > Accounts: approve the account asked for Asha Verma.
 9. Requests & grants > Grants: search Deep Learning and Revoke the line given to the person HEADNAME.
10. Audit log: everything above is recorded.

C. BACK IN head.cai.ml
11. New chat: What is the trial price per unit and the lowest acceptable price for TowerCell?
    It is answered now.
12. New chat: What is the bill of materials cost and supplier quote for MotorSense?
    Restricted again, because the access was revoked a moment ago.

Both accounts use the sample password, except that dg.niart keeps its own if it existed before the sample was loaded.
"""


def main():
    say("HRAG demo activity (NIART sample)\n")
    url = os.environ.get("HRAG_DEMO_URL") or input("Server address [http://localhost:8000]: ").strip() \
        or "http://localhost:8000"
    server = Server(url if "://" in url else "http://" + url)
    server.call("GET", "/health")
    password = os.environ.get("HRAG_DEMO_PASSWORD") or getpass.getpass("Password of the sample accounts (not shown): ")
    if not os.environ.get("HRAG_DEMO_YES"):
        say("\nThis adds example chats, requests, grants and co-working to the data of that server.")
        input("Press Enter to continue, or close this window to stop. ")

    cache = {}

    def who(name):
        if name not in cache:
            cache[name] = Person(server, name, password)
        return cache[name]

    month = (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()
    approve = {"approve": True, "grant_to": "person", "max_level": "confidential", "expires_at": month}
    HEAD = "head.cai.ml"                                     # the one department head you sign in as
    GRID = "Grid Load Forecasting"
    fee = "What is the licence development fee and patent number for the grid load forecasting project?"
    steps = [
        ("Ordinary questions of the head", lambda: [question_only(who(HEAD), q) for q in (
            "What results has the Grid Load Forecasting project reported?", fee,
            "how many projects are there?", "list the documents shared with me")]),
        ("A restricted question of the head, left for you to request", lambda: question_only(
            who(HEAD), "What is the trial price per unit and the lowest acceptable price for TowerCell?")),
        ("The head's own request: approved", lambda: access_request(
            who(HEAD), "What is the bill of materials cost and supplier quote for MotorSense?",
            who("head.cai.dl"), dict(approve, note="For the cost review"))),
        ("The head's own request: denied", lambda: access_request(
            who(HEAD), "What is the approved salary band for a new research scientist in Natural Language Processing?",
            who("head.cai.nlp"), {"approve": False, "note": "Salary bands are not shared outside the department"})),
        ("The head's own request: waiting", lambda: access_request(
            who(HEAD), "What is the pilot fee and target selling price per cell for PickMate?", who("head.cai.vision"))),
        ("A request to the head: already approved", lambda: access_request(
            who("sci.cai.vision"), "What is the patent number of the grid load forecasting method?", who(HEAD),
            dict(approve, note="For the patent search"))),
        ("A request to the head: already denied", lambda: access_request(
            who("sci.cai.nlp"), "What are the commercial terms of the grid load forecasting licence?", who(HEAD),
            {"approve": False, "note": "Under negotiation, ask again next quarter"})),
        ("A request to the head: waiting", lambda: access_request(who("sci.cai.dl"), fee, who(HEAD))),
        ("Another request to the head: waiting", lambda: access_request(
            who("sci.cric.trials"), "What is the licence development fee for the grid load forecasting project?",
            who(HEAD))),
        ("A joint-project request to the head: waiting", lambda: project_request(
            who("sci.esrl.battery"), who(HEAD), GRID, "Need the cost assumptions for the storage study")),
        ("The head shares a project with a whole laboratory", lambda: grant(
            who(HEAD), "branch", who("dir.cric").me["branch_id"], who("dir.cric").me["unit_name"], GRID)),
        ("The head shares and then revokes", lambda: grant(
            who(HEAD), "dept", who("head.cai.nlp").dept, who("head.cai.nlp").me["dept_name"], GRID, revoke=True)),
        ("Co-working the head accepted earlier", lambda: invite(
            who("head.esrl.materials"), who(HEAD), "TandemX Perovskite-Silicon Cells",
            "Help us model the degradation data", accept=True)),
        ("An invitation waiting for the head", lambda: invite(
            who("head.esrl.fuelcell"), who(HEAD), "ElectroH2 Low-Cost PEM Electrolyser",
            "Could you forecast the electricity price for the stack?")),
        ("A request to co-work with the head: waiting", lambda: join(
            who(HEAD), who("head.cric.evaluation"), GRID, "Looking for groups with demand data to test on.",
            "We would like to try it on hospital power demand")),
        ("The head's request to co-work elsewhere: waiting", lambda: join(
            who("head.esrl.battery"), who(HEAD), "SSE-Screen Solid Electrolyte Screening",
            "Looking for help with machine-learned screening of electrolytes.",
            "We can contribute our screening models")),
        ("A project open to co-working, for the head to ask about", lambda: open_to_cowork(
            who("head.cric.trials"), "SugarSmart Diabetes Lifestyle Trial",
            "Open to groups who can help analyse activity data.")),
        ("The head's account request to headquarters: waiting", lambda: account_request(
            who(HEAD), "ra.cai.ml.demo", "Asha Verma")),
    ]

    failed = []
    for number, (title, action) in enumerate(steps, 1):
        say(f"\n[{number}/{len(steps)}] {title}")
        try:
            action()
        except Refused as e:
            say(f"   COULD NOT: {e.detail}")
            failed.append(title)

    guide = STEPS.replace("HEADNAME", who(HEAD).me.get("full_name") or HEAD)    # as the Grants screen names them
    say("\n" + "=" * 78 + "\n" + guide)
    notes = Path(sys.argv[1]).with_name("HRAG_demo_steps.txt")
    try:
        notes.write_text(guide, encoding="utf-8")
        say(f"This list is also saved in {notes}")
    except OSError:
        pass
    if failed:
        say("\nNOT everything worked: " + "; ".join(failed))
        return 1
    say("\nDone.")
    return 0


try:
    sys.exit(main())
except Stop as e:
    say(f"\nSTOP: {e}")
    sys.exit(1)
except KeyboardInterrupt:
    sys.exit(1)
