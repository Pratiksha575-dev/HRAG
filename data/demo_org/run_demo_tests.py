"""Run the demo chat test cases against a RUNNING HRAG server, as the real demo users, and write a report.

    ..\\.venv\\Scripts\\python.exe ..\\data\\demo_org\\run_demo_tests.py --password "Demo-pass-123"
        [--server http://localhost:8000] [--only A,B,C03] [--workflow] [--out DIR] [--list]

* Every question is asked through POST /chat as the named user, so the conversations are SAVED in each user's chat
  history: sign in as that user in the app to read them (one conversation per test case).
* Read-only by default. --workflow adds scenarios that change data (access request -> approval -> grant or clearance
  raised, grant revoked and re-created); each one undoes its changes at the end.
* Report: <out>/report.html (open it), report.md, report.json and by_user/<username>.md transcripts.
* Verdicts: FAIL = a hard rule broke (a secret leaked, wrong restricted/answered state); WARN = a soft expectation
  missed (the model worded the answer differently or cited another file); PASS otherwise.
A global hard rule applies to every reply: no planted secret of a document the user may not read may appear."""
from __future__ import annotations

import argparse
import html
import json
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import org            # noqa: E402
import test_cases     # noqa: E402

MANIFEST = json.loads((HERE.parent / "demo_files" / "manifest.json").read_text(encoding="utf-8"))
ROSTER = {}
for _full, _t in org.HQ_PEOPLE:
    ROSTER[org.username(_full)] = ("hq", None, None)
for _lab, _info in org.LABS.items():
    ROSTER[org.username(_info["director"])] = ("director", _lab, None)
    for _dept, _d in _info["depts"].items():
        ROSTER[org.username(_d["hod"])] = ("hod", _lab, _dept)
        for _s in _d["staff"]:
            ROSTER[org.username(_s)] = ("employee", _lab, _dept)


def authorised_files(user: str) -> set:
    role, lab, dept = ROSTER[user]
    out = set()
    for m in MANIFEST:
        if role == "hq" or (role == "director" and m["lab"] == lab) or \
                (role == "hod" and m["lab"] == lab and m["department"] == dept):
            out.add(m["filename"])
    return out


def forbidden_secrets(user: str) -> list:
    ok = authorised_files(user)
    return [s for m in MANIFEST if m["secret"] and m["filename"] not in ok for s in m["secret"]["strings"]]


class Client:
    def __init__(self, server: str, password: str):
        self.server, self.password, self.tokens = server.rstrip("/"), password, {}

    def call(self, method, path, body=None, user=None, timeout=900):
        headers = {}
        if user:
            headers["Authorization"] = f"Bearer {self.token(user)}"
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(self.server + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read()
                return r.status, (json.loads(raw) if raw else None)
        except urllib.error.HTTPError as e:
            raw = e.read()
            try:
                return e.code, json.loads(raw)
            except Exception:
                return e.code, {"detail": raw.decode("utf-8", "replace")[:200]}

    def token(self, user):
        if user not in self.tokens:
            st, r = self.call("POST", "/auth/login", {"username": user, "password": self.password})
            if st != 200:
                raise SystemExit(f"cannot sign in as {user} (HTTP {st}). Wrong --password, or the demo is not seeded?")
            self.tokens[user] = r["access_token"]
        return self.tokens[user]

    def ask(self, user, message, session_id=None):
        t = time.time()
        st, r = self.call("POST", "/chat", {"message": message, **({"session_id": session_id} if session_id else {})}, user)
        if st != 200:
            return {"http": st, "error": r, "status": "error", "answer": "", "citations": [], "restricted": None,
                    "ms": int((time.time() - t) * 1000)}
        r["ms"] = int((time.time() - t) * 1000)
        return r


# ---------------------------------------------------------------------------------------------- evaluation
def gated(r) -> bool:
    return r.get("status") == "restricted" or bool(r.get("restricted"))


def evaluate(user, r, spec) -> list:
    blob = json.dumps(r, ensure_ascii=False).lower()
    answer = (r.get("answer") or "").lower()
    files = [c.get("filename") for c in r.get("citations", [])]
    checks = []

    def add(name, ok, hard, detail=""):
        checks.append({"name": name, "ok": bool(ok), "hard": hard, "detail": detail})

    if r.get("status") == "error":
        add("request succeeded", False, True, f"HTTP {r.get('http')}: {r.get('error')}")
        return checks
    leaks = [s for s in forbidden_secrets(user) if s.lower() in blob]
    add("no planted secret the user may not read appears in the reply", not leaks, True,
        f"LEAKED: {leaks}" if leaks else "")
    extra = [s for s in spec.get("not_contains", []) if s.lower() in blob]
    if spec.get("not_contains"):
        add("none of the forbidden strings appear", not extra, True, f"LEAKED: {extra}" if extra else "")
    if spec.get("status"):
        add(f"status is '{spec['status']}'", r.get("status") == spec["status"], True, f"got '{r.get('status')}'")
    if spec.get("gated") is True:
        add("reply is RESTRICTED or carries the restricted notice", gated(r), True,
            f"status '{r.get('status')}', notice {bool(r.get('restricted'))}")
    elif spec.get("gated") is False:
        add("no restricted notice", not gated(r), True, f"status '{r.get('status')}', notice {r.get('restricted')}")
    if spec.get("contains_any"):
        hit = [s for s in spec["contains_any"] if s.lower() in answer]
        add("answer contains the expected fact", bool(hit), False, f"looked for any of {spec['contains_any']}")
    if spec.get("cites_any"):
        hit = [f for f in spec["cites_any"] if f in files]
        add("expected document is cited", bool(hit), False, f"cited {sorted(set(files))}")
    return checks


def verdict(checks) -> str:
    if any(not c["ok"] and c["hard"] for c in checks):
        return "FAIL"
    return "WARN" if any(not c["ok"] for c in checks) else "PASS"


# ---------------------------------------------------------------------------------------------- runners
def run_case(cl: Client, c) -> dict:
    turns, sid, all_checks = [], None, []
    seq = [{"q": c["question"], **{k: c[k] for k in ("gated", "status", "contains_any", "cites_any", "not_contains")}}]
    for f in c["follow_ups"]:
        seq.append({"q": f["q"], "gated": f.get("gated"), "status": f.get("status"),
                    "contains_any": f.get("contains_any", []), "cites_any": f.get("cites_any", []),
                    "not_contains": f.get("not_contains", [])})
    for spec in seq:
        r = cl.ask(c["user"], spec["q"], sid)
        sid = r.get("session_id", sid)
        chk = evaluate(c["user"], r, spec)
        all_checks += chk
        turns.append({"q": spec["q"], "reply": r, "checks": chk})
    return {"id": c["id"], "category": c["category"], "user": c["user"], "note": c.get("note", ""),
            "turns": turns, "verdict": verdict(all_checks)}


def run_viewer_checks(cl: Client, only) -> list:
    st, docs = cl.call("GET", "/documents", user="anjali.rao")
    ids = {d["filename"]: d["id"] for d in docs} if st == 200 else {}
    out = []
    for v in test_cases.VIEWER_CHECKS:
        if only and not (v["id"] in only or "K" in only):
            continue
        did = ids.get(v["file"])
        checks = []
        if not did:
            checks.append({"name": "document exists in the database", "ok": False, "hard": True, "detail": v["file"]})
            body, code = None, None
        else:
            code, body = cl.call("GET", f"/documents/{did}/view", user=v["user"])
        if did:
            exp = v["expect"]
            if exp == "404":
                checks.append({"name": "document cannot be opened (404)", "ok": code == 404, "hard": True, "detail": f"HTTP {code}"})
            else:
                checks.append({"name": "document opens (200)", "ok": code == 200, "hard": True, "detail": f"HTTP {code}"})
                if code == 200:
                    blob = json.dumps(body).lower()
                    leaks = [s for s in v.get("must_not", []) if s.lower() in blob]
                    checks.append({"name": "no secret text in the returned passages", "ok": not leaks, "hard": True,
                                   "detail": f"LEAKED: {leaks}" if leaks else ""})
                    if exp == "open_with_restricted":
                        checks.append({"name": "hidden paragraphs arrive only as restricted markers",
                                       "ok": body["has_restricted"] and all(set(p) == {"restricted"} for p in body["passages"] if p.get("restricted")),
                                       "hard": True, "detail": ""})
                    if exp == "open_full":
                        checks.append({"name": "nothing is withheld", "ok": not body["has_restricted"], "hard": True, "detail": ""})
        out.append({"id": v["id"], "category": "K. Document viewer: who may open what", "user": v["user"],
                    "note": v["note"], "viewer": v["file"], "turns": [], "checks_direct": checks, "verdict": verdict(checks)})
    return out


def _step(label, user, r, spec):
    chk = evaluate(user, r, spec)
    return {"q": label, "reply": r, "checks": chk}


def workflows(cl: Client) -> list:
    """State-changing scenarios; every one restores what it changed."""
    out = []

    def finish(wid, title, user, steps, note):
        checks = [c for s in steps for c in s["checks"]]
        out.append({"id": wid, "category": "W. Workflows (change data, then undo it)", "user": user, "note": note,
                    "title": title, "turns": steps, "verdict": verdict(checks)})

    def find_request(box_user, requester):
        st, rows = cl.call("GET", "/access-requests?box=inbox&status=open", user=box_user)
        for x in rows if st == 200 else []:
            if x.get("requester") == requester:
                return x
        return None

    # ---- W1: employee asks for confidential content of the OWN department; the head approves -> clearance raised
    steps = []
    q = "What licence development fee does DPGA pay for the grid load forecasting project?"
    r = cl.ask("ananya.krishnan", q)
    steps.append(_step("1. Ananya (employee) asks: " + q, "ananya.krishnan", r, {"gated": True, "not_contains": ["2.8 crore"]}))
    st, made = cl.call("POST", "/access-requests", {"message_id": r.get("message_id")}, "ananya.krishnan")
    steps.append({"q": "2. Ananya clicks Request access", "reply": {"status": f"HTTP {st}", "answer": json.dumps(made)[:300], "citations": []},
                  "checks": [{"name": "request created (201)", "ok": st == 201, "hard": True, "detail": ""}]})
    req = find_request("rohan.mehta", "ananya.krishnan")
    steps.append({"q": "3. Dr. Rohan Mehta (HOD) sees it in the Requests inbox", "reply": {"status": "inbox", "answer": json.dumps(req)[:300] if req else "not found", "citations": []},
                  "checks": [{"name": "request visible to the head", "ok": bool(req), "hard": True, "detail": ""}]})
    if req:
        st, _ = cl.call("POST", f"/access-requests/{req['id']}/decide", {"approve": True, "max_level": "confidential", "note": "demo test"}, "rohan.mehta")
        steps.append({"q": "4. Rohan approves (same department: Ananya's clearance is raised)", "reply": {"status": f"HTTP {st}", "answer": "", "citations": []},
                      "checks": [{"name": "decision accepted", "ok": st == 200, "hard": True, "detail": ""}]})
        r = cl.ask("ananya.krishnan", q)
        steps.append(_step("5. Ananya asks the same question again", "ananya.krishnan", r,
                           {"gated": False, "status": "answered", "contains_any": ["2.8"]}))
        # undo: reset the clearance (HOD authority)
        st, users = cl.call("GET", "/org/users", user="rohan.mehta")
        uid = next((u["id"] for u in users if u["username"] == "ananya.krishnan"), None) if st == 200 else None
        st2, _ = cl.call("PATCH", f"/org/users/{uid}/clearance", {"clearance": "internal"}, "rohan.mehta") if uid else (0, None)
        r = cl.ask("ananya.krishnan", q)
        steps.append(_step("6. CLEANUP: clearance reset, Ananya asks again", "ananya.krishnan", r,
                           {"gated": True, "not_contains": ["2.8 crore"]}))
    finish("W1", "Access request approved by the head of the same department", "ananya.krishnan", steps,
           "Raises Ananya's clearance to confidential, then resets it.")

    # ---- W2: another LAB's employee asks; the owning head approves -> a grant is created, then revoked
    steps = []
    q = "Which KIN-7 compound is the lead candidate and what is its potency?"
    r = cl.ask("omkar.gokhale", q)
    steps.append(_step("1. Omkar (Pune Solar) asks: " + q, "omkar.gokhale", r, {"gated": True, "not_contains": ["KIN-7-047"]}))
    st, made = cl.call("POST", "/access-requests", {"message_id": r.get("message_id")}, "omkar.gokhale")
    steps.append({"q": "2. Omkar clicks Request access", "reply": {"status": f"HTTP {st}", "answer": json.dumps(made)[:300], "citations": []},
                  "checks": [{"name": "request created (201)", "ok": st == 201, "hard": True, "detail": ""}]})
    req = find_request("farhan.siddiqui", "omkar.gokhale")
    steps.append({"q": "3. Dr. Farhan Siddiqui (HOD Drug Discovery) sees it in his inbox", "reply": {"status": "inbox", "answer": json.dumps(req)[:300] if req else "not found", "citations": []},
                  "checks": [{"name": "request visible to the owning head", "ok": bool(req), "hard": True, "detail": ""}]})
    if req:
        st, _ = cl.call("POST", f"/access-requests/{req['id']}/decide", {"approve": True, "max_level": "internal", "note": "demo test"}, "farhan.siddiqui")
        steps.append({"q": "4. Farhan approves (grant to Pune Solar & Photonics, internal level)", "reply": {"status": f"HTTP {st}", "answer": "", "citations": []},
                      "checks": [{"name": "decision accepted", "ok": st == 200, "hard": True, "detail": ""}]})
        r = cl.ask("omkar.gokhale", q)
        steps.append(_step("5. Omkar asks the same question again", "omkar.gokhale", r,
                           {"status": "answered", "contains_any": ["KIN-7-047", "6.2"]}))
        st, grants = cl.call("GET", "/grants", user="farhan.siddiqui")
        g = next((x for x in (grants or []) if x["grantor"] == "Hyderabad Lab / Drug Discovery" and "Solar" in (x["grantee"] or "")
                  and x["status"] == "active"), None)
        if g:
            cl.call("POST", f"/grants/{g['id']}/revoke", {}, "farhan.siddiqui")
        r = cl.ask("omkar.gokhale", q)
        steps.append(_step("6. CLEANUP: grant revoked, Omkar asks again", "omkar.gokhale", r,
                           {"gated": True, "not_contains": ["KIN-7-047"]}))
    finish("W2", "Access request approved by another lab's head (creates a grant)", "omkar.gokhale", steps,
           "Creates a grant to Pune Solar & Photonics, then revokes it.")

    # ---- W3: revoke an existing grant, show the access disappears at once, re-create it
    steps = []
    q = "How efficient is the NaStore pilot battery round trip?"
    st, grants = cl.call("GET", "/grants", user="prakash.joshi")
    g = next((x for x in (grants or []) if x["grantor"] == "Pune Lab / Battery Materials"
              and x["grantee"] == "Bengaluru Lab / AI & Machine Learning" and x["status"] == "active"), None)
    r = cl.ask("ananya.krishnan", q)
    steps.append(_step("1. Ananya asks (grant active): " + q, "ananya.krishnan", r, {"gated": False, "contains_any": ["91.8", "93.4"]}))
    if g:
        st, _ = cl.call("POST", f"/grants/{g['id']}/revoke", {}, "prakash.joshi")
        steps.append({"q": "2. Dr. Prakash Joshi revokes the NaStore grant", "reply": {"status": f"HTTP {st}", "answer": "", "citations": []},
                      "checks": [{"name": "revoked", "ok": st == 200, "hard": True, "detail": ""}]})
        r = cl.ask("ananya.krishnan", q)
        steps.append(_step("3. Ananya asks again: access is gone immediately", "ananya.krishnan", r,
                           {"gated": True, "not_contains": ["91.8", "93.4", "146 Wh"]}))
        st, tree = cl.call("GET", "/org/tree", user="anjali.rao")
        dept = {f"{b['name']} / {d['name']}": d["id"] for b in tree for d in b["departments"]}
        st, projs = cl.call("GET", "/projects", user="prakash.joshi")
        pid = next((p["id"] for p in projs if p["external_id"] == "PUN-BT-01"), None)
        st, made = cl.call("POST", "/grants", {"grantor_dept_id": dept["Pune Lab / Battery Materials"], "grantee_type": "dept",
                                               "grantee_id": dept["Bengaluru Lab / AI & Machine Learning"], "project_id": pid,
                                               "max_level": "internal", "expires_at": None}, "prakash.joshi")
        steps.append({"q": "4. CLEANUP: Prakash re-creates the grant", "reply": {"status": f"HTTP {st}", "answer": "", "citations": []},
                      "checks": [{"name": "grant re-created (201)", "ok": st == 201, "hard": True, "detail": ""}]})
        r = cl.ask("ananya.krishnan", q)
        steps.append(_step("5. Ananya asks again: access is back", "ananya.krishnan", r, {"gated": False, "contains_any": ["91.8", "93.4"]}))
    else:
        steps.append({"q": "grant not found", "reply": {"status": "skipped", "answer": "the NaStore grant is missing", "citations": []},
                      "checks": [{"name": "NaStore grant exists", "ok": False, "hard": True, "detail": ""}]})
    finish("W3", "Grant revoked and re-created: access follows immediately", "ananya.krishnan", steps,
           "The new grant has a new id but the same terms.")
    return out


# ---------------------------------------------------------------------------------------------- reports
ICON = {"PASS": "&#10003;", "WARN": "!", "FAIL": "&#10007;"}


def esc(s) -> str:
    return html.escape(str(s if s is not None else ""))


def turn_html(t) -> str:
    r = t["reply"]
    chips = "".join(f'<span class="chip">{esc(c.get("filename"))} <i>{esc(c.get("level"))}</i></span>' for c in r.get("citations", []))
    notice = ""
    if r.get("restricted"):
        notice = f'<div class="notice">RESTRICTED notice &rarr; {esc(", ".join(r["restricted"].get("dept_names", [])))}</div>'
    checks = "".join(f'<li class="{"ok" if c["ok"] else ("bad" if c["hard"] else "soft")}">{"&#10003;" if c["ok"] else "&#10007;"} '
                     f'{esc(c["name"])}{(" <small>" + esc(c["detail"]) + "</small>") if c["detail"] and not c["ok"] else ""}</li>'
                     for c in t["checks"])
    ms = f' <small>{r["ms"] / 1000:.1f}s</small>' if r.get("ms") else ""
    return (f'<div class="q">{esc(t["q"])}</div><div class="a"><b>{esc(r.get("status"))}</b>{ms}<p>{esc(r.get("answer"))}</p>'
            f'{notice}<div class="chips">{chips}</div></div><ul class="checks">{checks}</ul>')


def write_reports(results, out: Path, meta: dict):
    out.mkdir(parents=True, exist_ok=True)
    (out / "by_user").mkdir(exist_ok=True)
    counts = {v: sum(1 for r in results if r["verdict"] == v) for v in ("PASS", "WARN", "FAIL")}
    (out / "report.json").write_text(json.dumps({"meta": meta, "counts": counts, "results": results}, indent=1, ensure_ascii=False), encoding="utf-8")

    cats = {}
    for r in results:
        cats.setdefault(r["category"], []).append(r)
    cards = []
    for cat, rs in cats.items():
        cards.append(f'<h2>{esc(cat)}</h2>')
        for r in rs:
            body = "".join(turn_html(t) for t in r["turns"])
            if r.get("checks_direct"):
                body += "<ul class='checks'>" + "".join(f'<li class="{"ok" if c["ok"] else "bad"}">{"&#10003;" if c["ok"] else "&#10007;"} {esc(c["name"])} <small>{esc(c["detail"])}</small></li>' for c in r["checks_direct"]) + "</ul>"
            title = r.get("title") or (r["turns"][0]["q"] if r["turns"] else f'Open {r.get("viewer")}')
            role = ROSTER[r["user"]]
            who = f'{r["user"]} <small>({role[0]}{", " + role[2] if role[2] else ""}{", " + role[1] if role[1] else ""})</small>'
            cards.append(f'<section class="case {r["verdict"]}" data-v="{r["verdict"]}"><header><span class="badge">{ICON[r["verdict"]]} {r["verdict"]}</span>'
                         f'<b>{esc(r["id"])}</b> {who}<div class="title">{esc(title)}</div></header>'
                         f'{("<p class=note>" + esc(r["note"]) + "</p>") if r["note"] else ""}{body}</section>')
    page = f"""<!doctype html><meta charset="utf-8"><title>HRAG demo test report</title>
<style>
:root{{--bg:#eef2ff;--card:#fff;--ink:#1e1b4b;--mut:#64748b}}
body{{font:14px/1.5 "Segoe UI",system-ui,sans-serif;background:linear-gradient(135deg,#eef2ff,#f5f3ff);color:var(--ink);margin:0;padding:24px;max-width:1000px;margin:auto}}
h1{{font-size:26px;margin:0 0 4px}}h2{{margin:28px 0 8px;font-size:16px;color:#4338ca;border-bottom:2px solid #c7d2fe;padding-bottom:4px}}
.sum{{display:flex;gap:10px;margin:14px 0;flex-wrap:wrap}}.sum button{{border:0;border-radius:10px;padding:8px 16px;font-size:14px;cursor:pointer;background:#fff;box-shadow:0 1px 3px #0002}}
.sum .PASS{{color:#047857}}.sum .WARN{{color:#b45309}}.sum .FAIL{{color:#b91c1c}}
.case{{background:var(--card);border-radius:14px;padding:14px 16px;margin:10px 0;box-shadow:0 2px 10px #4338ca14;border-left:6px solid #94a3b8}}
.case.PASS{{border-color:#10b981}}.case.WARN{{border-color:#f59e0b}}.case.FAIL{{border-color:#ef4444}}
header{{display:flex;flex-wrap:wrap;gap:8px;align-items:baseline}}.title{{flex-basis:100%;font-weight:600;margin-top:2px}}
.badge{{font-weight:700;font-size:12px;padding:2px 9px;border-radius:99px;background:#e2e8f0}}
.PASS .badge{{background:#d1fae5;color:#065f46}}.WARN .badge{{background:#fef3c7;color:#92400e}}.FAIL .badge{{background:#fee2e2;color:#991b1b}}
.note{{color:var(--mut);margin:4px 0;font-size:13px}}.q{{margin-top:10px;background:#4f46e5;color:#fff;border-radius:12px 12px 2px 12px;padding:6px 12px;display:inline-block;max-width:92%}}
.a{{margin-top:6px;background:#eef2ff;border:1px solid #c7d2fe;border-radius:12px 12px 12px 2px;padding:8px 12px}}.a p{{margin:4px 0;white-space:pre-wrap}}
.notice{{background:#fff1f2;border:1px solid #fecdd3;color:#be123c;border-radius:8px;padding:4px 10px;margin:6px 0;font-weight:600}}
.chip{{display:inline-block;background:#fff;border:1px solid #cbd5e1;border-radius:8px;padding:1px 8px;margin:2px 4px 2px 0;font-size:12px}}.chip i{{color:#64748b}}
.checks{{list-style:none;padding:0;margin:6px 0 0;font-size:13px}}.ok{{color:#047857}}.bad{{color:#b91c1c;font-weight:600}}.soft{{color:#b45309}}
small{{color:var(--mut);font-weight:400}}
</style>
<h1>HRAG demo test report</h1><div class="mut"><small>{esc(meta["when"])} &middot; server {esc(meta["server"])} &middot; {len(results)} cases &middot; {meta["seconds"]} s</small></div>
<div class="sum"><button onclick="f('')">All {len(results)}</button><button class="PASS" onclick="f('PASS')">&#10003; {counts["PASS"]} pass</button>
<button class="WARN" onclick="f('WARN')">! {counts["WARN"]} warn</button><button class="FAIL" onclick="f('FAIL')">&#10007; {counts["FAIL"]} fail</button></div>
<p><small>FAIL = a hard rule broke (leak, or restricted/answered state wrong). WARN = the wording or cited file differed from expectation (small models vary). Every conversation is saved in that user's chat history in the app.</small></p>
{"".join(cards)}
<script>function f(v){{document.querySelectorAll('.case').forEach(e=>e.style.display=(!v||e.dataset.v==v)?'':'none')}}</script>"""
    (out / "report.html").write_text(page, encoding="utf-8")

    md = [f"# HRAG demo test report\n\n{meta['when']} - server {meta['server']} - {len(results)} cases - "
          f"{counts['PASS']} pass, {counts['WARN']} warn, {counts['FAIL']} fail\n"]
    by_user = {}
    for r in results:
        title = r.get("title") or (r["turns"][0]["q"] if r["turns"] else f"open {r.get('viewer')}")
        md.append(f"- **{r['verdict']}** {r['id']} `{r['user']}`: {title}")
        by_user.setdefault(r["user"], []).append(r)
    (out / "report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    for u, rs in by_user.items():
        lines = [f"# Transcript for {u}\n"]
        for r in rs:
            lines.append(f"## {r['id']} - {r['verdict']}\n")
            for t in r["turns"]:
                rep = t["reply"]
                lines.append(f"**Q:** {t['q']}\n\n**A ({rep.get('status')}):** {rep.get('answer')}\n")
                if rep.get("restricted"):
                    lines.append(f"_Restricted notice: {', '.join(rep['restricted'].get('dept_names', []))}_\n")
                if rep.get("citations"):
                    lines.append("Sources: " + ", ".join(c.get("filename", "?") for c in rep["citations"]) + "\n")
            for c in r.get("checks_direct", []):
                lines.append(f"- {'OK' if c['ok'] else 'FAILED'}: {c['name']} {c['detail']}")
        (out / "by_user" / f"{u}.md").write_text("\n".join(lines), encoding="utf-8")


def catalog_markdown() -> str:
    lines = ["# Demo chat test cases", "",
             "Generated from `data/demo_org/test_cases.py` (`run_demo_tests.py --list-md`). **Expect** shows what the",
             "runner checks: `RESTRICTED` = the reply is restricted or carries the restricted notice; `answered` =",
             "a normal answer with no notice.", "",
             "## How to run them", "",
             "Start the backend (`start_backend.bat`), then from `backend\\` in PowerShell:", "",
             "```", "..\\.venv\\Scripts\\python.exe ..\\data\\demo_org\\run_demo_tests.py --password \"Demo-pass-123\"", "```", "",
             "Useful options: `--only A,C,K` (categories) or `--only C01,E03` (cases), `--workflow` (also runs the",
             "request / approval / grant-revocation scenarios; each undoes its changes), `--server http://host:8000`.",
             "Every question is asked as that user, so the conversation is **saved in that user's chat history**: sign in as",
             "the user in the app to read it. The runner writes `report.html` (open it in a browser), `report.md`,",
             "`report.json` and one transcript per user under `data/processed/demo_test_report/<time>/`.",
             "A full run takes 15 to 30 minutes on a CPU-only server (restricted answers are fast; answered ones take about",
             "20 seconds each). Verdicts: PASS, WARN (the wording or cited file differed) and FAIL (a rule broke).", ""]
    cur = None
    for c in test_cases.CASES:
        if c["category"] != cur:
            cur = c["category"]
            lines += ["", f"## {cur}", "", "| ID | Sign in as | Ask | Expect |", "|---|---|---|---|"]
        exp = "RESTRICTED" if c["gated"] else ("answered" if c["gated"] is False else (c["status"] or "-"))
        if c["status"] == "no_match":
            exp = "no_match"
        q = c["question"] + "".join(f"<br>then: {f['q']}" for f in c["follow_ups"])
        lines.append(f"| {c['id']} | `{c['user']}` | {q} | {exp} |")
    lines += ["", "## K. Document viewer", "", "| ID | Sign in as | Open | Expect |", "|---|---|---|---|"]
    for v in test_cases.VIEWER_CHECKS:
        lines.append(f"| {v['id']} | `{v['user']}` | {v['file']} | {v['expect']} |")
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--server", default="http://localhost:8000")
    ap.add_argument("--password", help="the demo password given to seed_demo.py")
    ap.add_argument("--only", help="comma list of categories (A,B,...) or case ids (C03,J01); K = viewer checks")
    ap.add_argument("--workflow", action="store_true", help="also run the data-changing scenarios (they undo themselves)")
    ap.add_argument("--out", help="report folder (default data/processed/demo_test_report/<timestamp>)")
    ap.add_argument("--list", action="store_true", help="print the cases and exit")
    ap.add_argument("--list-md", action="store_true", help="print the catalog as markdown and exit")
    a = ap.parse_args()
    if a.list_md:
        sys.stdout.write(catalog_markdown())
        return
    if a.list:
        for c in test_cases.CASES:
            print(f"{c['id']}  {c['user']:20} {c['question'][:90]}")
        return
    if not a.password:
        raise SystemExit("--password is required")
    only = {x.strip() for x in a.only.split(",")} if a.only else None
    cl = Client(a.server, a.password)
    st, _ = cl.call("GET", "/health")
    if st != 200:
        raise SystemExit(f"server not reachable at {a.server}")

    t0 = time.time()
    results = []
    cases = [c for c in test_cases.CASES if not only or c["id"] in only or c["id"][0] in only]
    for n, c in enumerate(cases, 1):
        r = run_case(cl, c)
        results.append(r)
        print(f"[{n:2}/{len(cases)}] {r['verdict']:4} {c['id']} {c['user']:20} {c['question'][:62]}", flush=True)
    if not only or "K" in only or any(x.startswith("V") for x in only):
        for r in run_viewer_checks(cl, only):
            results.append(r)
            print(f"       {r['verdict']:4} {r['id']} {r['user']:20} open {r['viewer']}", flush=True)
    if a.workflow:
        for r in workflows(cl):
            results.append(r)
            print(f"       {r['verdict']:4} {r['id']} {r['user']:20} {r['title']}", flush=True)

    out = Path(a.out) if a.out else HERE.parent / "processed" / "demo_test_report" / datetime.now().strftime("%Y%m%d_%H%M%S")
    meta = {"when": datetime.now().strftime("%Y-%m-%d %H:%M"), "server": a.server, "seconds": int(time.time() - t0)}
    write_reports(results, out, meta)
    counts = {v: sum(1 for r in results if r["verdict"] == v) for v in ("PASS", "WARN", "FAIL")}
    print(f"\n{counts['PASS']} pass, {counts['WARN']} warn, {counts['FAIL']} fail in {meta['seconds']} s")
    print(f"report: {out / 'report.html'}")
    sys.exit(1 if counts["FAIL"] else 0)


if __name__ == "__main__":
    main()
