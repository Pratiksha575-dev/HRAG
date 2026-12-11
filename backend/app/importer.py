"""Load any organisation from a folder, so nobody has to type it in screen by screen.

The folder holds the structure as spreadsheets and/or one org.json:
  units.csv, departments.csv, people.csv, projects.csv, teams.csv, grants.csv, names.csv
  org.json        the same things as "units", "departments", "people", "projects", "grants", "profile"
  documents.csv   optional: file,department,project,level,restricted,share_with_partners,view_only,type
  (the document files named in documents.csv, relative to the folder)

See data/README_IMPORT.md for the full format. Everything is checked BEFORE anything is written. Importing again adds
only what is missing; existing accounts and their passwords are never changed. Documents go through the same
ingestion service as uploads in the app."""
from __future__ import annotations

import csv
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Dict, List, Optional

from . import audit, db, maintenance, profile
from .access import check_partner_sharing
from .ingest import IngestError, ingest_document
from .parsing import SUPPORTED
from .policy import Level
from .routers.grants import create_grant_row
from .security import hash_password

UNIT_KINDS = ("headquarters", "cluster", "laboratory")
ROLES = ("hq", "director", "hod", "employee")
LEVELS = tuple(level.name.lower() for level in Level)
USERNAME = re.compile(r"^[A-Za-z0-9_.-]{3,64}$")
TRUE = ("1", "true", "yes", "y")


class ImportProblem(Exception):
    """The folder cannot be imported; .problems lists everything that is wrong."""

    def __init__(self, problems: List[str]):
        super().__init__("\n".join(problems))
        self.problems = problems


def _csv(path: Path) -> List[dict]:
    if not path.is_file():
        return []
    try:
        text = path.read_text(encoding="utf-8-sig")                  # utf-8-sig: files saved by Excel
    except UnicodeDecodeError:
        raise ImportProblem([f"{path.name}: save it as 'CSV UTF-8'"])
    head = text.split("\n", 1)[0]
    delimiter = ";" if ";" in head and "," not in head else ","        # some spreadsheet settings use semicolons
    rows = csv.DictReader(text.splitlines(), delimiter=delimiter)
    out = [{(k or "").strip().lower(): (v or "").strip() for k, v in row.items() if k is not None} for row in rows]
    return [r for r in out if any(r.values())]


# words people naturally type in a spreadsheet
KIND_WORDS = {"hq": "headquarters", "head office": "headquarters", "lab": "laboratory", "laboratory": "laboratory",
              "centre": "laboratory", "center": "laboratory", "institute": "laboratory"}
ROLE_WORDS = {"headquarters": "hq", "admin": "hq", "head": "hod", "department head": "hod", "staff": "employee",
              "unit head": "director"}
LEVEL_WORDS = {"institute-wide": "public", "institute wide": "public", "laboratory": "lab", "department": "internal"}


def _level(value) -> str:
    v = str(value or "internal").strip().lower()
    return LEVEL_WORDS.get(v, v)


def _spreadsheets(folder: Path, out: dict) -> None:
    for r in _csv(folder / "names.csv"):
        if r.get("setting"):
            out["profile"][r["setting"]] = r.get("value", "")
    for r in _csv(folder / "units.csv"):
        kind = (r.get("type") or r.get("kind") or "laboratory").lower()
        out["units"].append({"key": r.get("key") or r.get("name"), "name": r.get("name"),
                             "kind": KIND_WORDS.get(kind, kind), "parent": r.get("parent") or None,
                             "code": r.get("code") or None, "town": r.get("town") or None,
                             "about": r.get("about") or None})
    for r in _csv(folder / "departments.csv"):
        out["departments"].append({"key": r.get("key") or r.get("name"), "unit": r.get("unit"), "name": r.get("name"),
                                   "audit_wide": _flag(r.get("reads_activity_log"))})
    for r in _csv(folder / "people.csv"):
        out["people"].append({**r, "designation": r.get("job_title") or None})
    for r in _csv(folder / "projects.csv"):
        out["projects"].append({"key": r.get("key") or r.get("name"), "name": r.get("name"),
                                "reference": r.get("reference") or None, "department": r.get("department"),
                                "description": r.get("description") or None, "team": [],
                                "partners": [x.strip() for x in (r.get("partners") or "").split(";") if x.strip()]})
    by_key = {p.get("key"): p for p in out["projects"]}
    for i, r in enumerate(_csv(folder / "teams.csv"), 2):
        project = by_key.get(r.get("project"))
        if project is None:
            raise ImportProblem([f"teams.csv line {i}: unknown project '{r.get('project')}'"])
        project.setdefault("team", []).append({"username": r.get("username"), "role": (r.get("role") or "member").lower(),
                                               "cleared": _flag(r.get("cleared"))})
    for r in _csv(folder / "grants.csv"):
        out["grants"].append({"from": r.get("from"), "to": {(r.get("to_type") or "department").lower(): r.get("to")},
                              "project": r.get("project") or None, "level": _level(r.get("level")),
                              "days": r.get("days") or None})


def _flag(value) -> bool:
    return value is True or str(value or "").strip().lower() in TRUE


def read(folder: Path, document_paths: Optional[set] = None) -> dict:
    """Parse and validate the folder. Raises ImportProblem; touches no database. With `document_paths` (relative
    paths, "/" separated) the document files themselves are elsewhere (the app uploads them afterwards)."""
    folder = Path(folder)
    spec = folder / "org.json"
    data = {}
    if spec.is_file():
        try:
            data = json.loads(spec.read_text(encoding="utf-8-sig"))
        except (json.JSONDecodeError, UnicodeDecodeError) as e:
            raise ImportProblem([f"org.json is not valid JSON: {e}"])
    elif not (folder / "units.csv").is_file():
        raise ImportProblem(["neither units.csv nor org.json found in the folder"])
    bad: List[str] = []
    out = {"folder": folder, "profile": dict(data.get("profile") or {})}
    for name in ("units", "departments", "people", "projects", "grants"):
        out[name] = list(data.get(name) or [])
    out["retired"] = [str(n) for n in data.get("retired") or []]
    _spreadsheets(folder, out)
    out["documents"] = _csv(folder / "documents.csv")

    unknown = set(out["profile"]) - set(profile.DEFAULTS)
    if unknown:
        bad.append(f"profile: unknown setting(s) {', '.join(sorted(unknown))}")

    def index(rows, what) -> Dict[str, dict]:
        found: Dict[str, dict] = {}
        for i, r in enumerate(rows, 1):
            key = r.get("key")
            if not key or not str(r.get("name") or "").strip():
                bad.append(f"{what} #{i}: needs a key and a name")
            elif key in found:
                bad.append(f"{what}: key '{key}' used twice")
            else:
                found[key] = r
        return found

    units = index(out["units"], "units")
    names = [u["name"] for u in units.values()]
    bad += [f"units: the name '{n}' is used twice" for n in sorted({n for n in names if names.count(n) > 1})]
    for key, u in units.items():
        if u.get("kind", "laboratory") not in UNIT_KINDS:
            bad.append(f"unit '{key}': kind must be one of {', '.join(UNIT_KINDS)}")
        seen, cur = set(), u
        while cur and cur.get("parent"):
            if cur["parent"] not in units:
                bad.append(f"unit '{key}': unknown parent '{cur['parent']}'")
                break
            if cur["parent"] in seen:
                bad.append(f"unit '{key}': the parents form a loop")
                break
            seen.add(cur["parent"])
            cur = units[cur["parent"]]

    depts = index(out["departments"], "departments")
    pairs: set = set()
    for key, d in depts.items():
        if d.get("unit") not in units:
            bad.append(f"department '{key}': unknown unit '{d.get('unit')}'")
        if (d.get("unit"), d["name"]) in pairs:
            bad.append(f"department '{d['name']}' appears twice in the same unit")
        pairs.add((d.get("unit"), d["name"]))

    people: Dict[str, dict] = {}
    heads: set = set()
    for i, p in enumerate(out["people"], 1):
        u, role = str(p.get("username") or ""), str(p.get("role") or "").lower()
        p["role"] = role = ROLE_WORDS.get(role, role)
        if not USERNAME.match(u):
            bad.append(f"person #{i}: sign-in name '{u}' must be 3-64 letters, digits, . _ -")
            continue
        if u in people:
            bad.append(f"person '{u}' appears twice")
        people[u] = p
        if role not in ROLES:
            bad.append(f"person '{u}': role must be one of {', '.join(ROLES)}")
        elif role in ("hod", "employee") and p.get("department") not in depts:
            bad.append(f"person '{u}': unknown department '{p.get('department')}'")
        elif role == "director" and p.get("unit") not in units:
            bad.append(f"person '{u}': unknown unit '{p.get('unit')}'")
        if role == "hod":
            if p.get("department") in heads:
                bad.append(f"department '{p.get('department')}' has two heads")
            heads.add(p.get("department"))

    projects = index(out["projects"], "projects")
    for key, pr in projects.items():
        owner, partners = pr.get("department"), pr.get("partners") or []
        for d in [owner, *partners]:
            if d not in depts:
                bad.append(f"project '{key}': unknown department '{d}'")
        for m in pr.get("team") or []:
            who = people.get(m.get("username"))
            if not who:
                bad.append(f"project '{key}': team member '{m.get('username')}' is not in the people list")
            elif who.get("department") not in [owner, *partners]:
                bad.append(f"project '{key}': '{m['username']}' is not in a department of this project")
            if m.get("role", "member") not in ("pi", "member"):
                bad.append(f"project '{key}': team role must be pi or member")

    for i, g in enumerate(out["grants"], 1):
        to = g.get("to") or {}
        if g.get("from") not in depts:
            bad.append(f"grant #{i}: unknown department '{g.get('from')}'")
        targets = {"department": depts, "unit": units, "person": people}
        if len(to) != 1 or next(iter(to), None) not in targets or next(iter(to.values())) not in targets[next(iter(to))]:
            bad.append(f"grant #{i}: 'to' must name one known department, unit or person")
        if g.get("project") and g["project"] not in projects:
            bad.append(f"grant #{i}: unknown project '{g['project']}'")
        if g.get("level", "internal") not in LEVELS:
            bad.append(f"grant #{i}: level must be one of {', '.join(LEVELS)}")

    for i, doc in enumerate(out["documents"], 2):                    # line numbers as a spreadsheet shows them
        where = f"documents.csv line {i}"
        name = doc["file"] = (doc.get("file") or "").replace("\\", "/").removeprefix("./")
        if document_paths is None:
            path = (folder / name).resolve()
            found = bool(name) and folder.resolve() in path.parents and path.is_file()
        else:
            found = name in document_paths
        if not found:
            bad.append(f"{where}: file '{name}' not found inside the folder")
        elif Path(name).suffix.lower() not in SUPPORTED:
            bad.append(f"{where}: unsupported file type '{Path(name).suffix}'")
        if doc.get("department") not in depts:
            bad.append(f"{where}: unknown department '{doc.get('department')}'")
        pr = projects.get(doc.get("project")) if doc.get("project") else None
        if doc.get("project") and (not pr or doc.get("department") not in [pr.get("department"), *(pr.get("partners") or [])]):
            bad.append(f"{where}: project '{doc.get('project')}' is unknown or does not include that department")
        doc["level"] = _level(doc.get("level"))
        if doc["level"] not in LEVELS:
            bad.append(f"{where}: level must be one of {', '.join(LEVELS)}")
        if _flag(doc.get("share_with_partners")) and (_flag(doc.get("restricted")) or not (pr and pr.get("partners"))):
            bad.append(f"{where}: sharing with partners needs a project with partners and a document that is not restricted")
    if bad:
        raise ImportProblem(bad)
    return out


def _one(conn, query: str, args) -> Optional[dict]:
    return conn.execute(query, args).fetchone()


def _actor(conn, dept_id) -> dict:
    """Whom an imported item is recorded under: the department's head, otherwise a headquarters account."""
    row = _one(conn, "SELECT id, role, branch_id, dept_id, clearance FROM users WHERE is_active AND "
                     "((role = 'hod' AND dept_id = %s) OR role = 'hq') ORDER BY (role = 'hq') LIMIT 1", (dept_id,))
    if not row:
        raise ImportProblem(["no headquarters account exists: create one first (app.cli create-hq)"])
    return row


def _load_structure(conn, spec: dict, password_for: Callable[[str], str], require_change: bool, stats: dict) -> dict:
    """Units, departments, people, projects, teams and grants, inside the caller's transaction."""
    ids = {"unit": {}, "dept": {}, "user": {}, "project": {}}
    if spec["profile"]:
        profile.update(conn, {k: str(v) for k, v in spec["profile"].items()})

    pending = list(spec["units"])
    while pending:                                                    # parents first, whatever order they are listed in
        u = next(x for x in pending if not x.get("parent") or x["parent"] in ids["unit"])
        pending.remove(u)
        row = _one(conn, "SELECT id FROM branches WHERE name = %s", (u["name"],))
        for old in u.get("former_names") or []:
            row = row or _one(conn, "SELECT id FROM branches WHERE name = %s", (old,))
        values = (u["name"], u.get("kind", "laboratory"), u.get("code"), ids["unit"].get(u.get("parent")),
                  u.get("town") or None, u.get("about") or None)
        if not row:
            row = _one(conn, "INSERT INTO branches(name, kind, code, parent_id, town, about) "
                             "VALUES (%s,%s,%s,%s,%s,%s) RETURNING id", values)
            stats["units"] += 1
        elif u.get("update"):                       # the file is the authority for this unit (name, place, notes)
            conn.execute("UPDATE branches SET name = %s, kind = %s, code = %s, parent_id = %s, "
                         "town = CASE WHEN about_edited THEN town ELSE %s END, "
                         "about = CASE WHEN about_edited THEN about ELSE %s END WHERE id = %s", values + (row["id"],))
        ids["unit"][u["key"]] = row["id"]

    for name in spec.get("retired") or []:          # closed or merged units go only when nothing at all is in them
        conn.execute("DELETE FROM branches b WHERE b.name = %s "
                     "AND NOT EXISTS (SELECT 1 FROM departments d WHERE d.branch_id = b.id) "
                     "AND NOT EXISTS (SELECT 1 FROM branches c WHERE c.parent_id = b.id) "
                     "AND NOT EXISTS (SELECT 1 FROM users u WHERE u.branch_id = b.id) "
                     "AND NOT EXISTS (SELECT 1 FROM grants g WHERE g.grantee_type = 'branch' AND g.grantee_id = b.id)",
                     (name,))

    dept_unit = {}
    for d in spec["departments"]:
        unit = ids["unit"][d["unit"]]
        row = _one(conn, "SELECT id FROM departments WHERE branch_id = %s AND name = %s", (unit, d["name"]))
        if not row:
            row = _one(conn, "INSERT INTO departments(branch_id, name, audit_wide) VALUES (%s,%s,%s) RETURNING id",
                       (unit, d["name"], _flag(d.get("audit_wide"))))
            stats["departments"] += 1
        ids["dept"][d["key"]], dept_unit[d["key"]] = row["id"], unit

    for p in spec["people"]:
        row = _one(conn, "SELECT id FROM users WHERE username = %s", (p["username"],))
        if not row:
            role = p["role"]
            dept = ids["dept"][p["department"]] if role in ("hod", "employee") else None
            unit = dept_unit[p["department"]] if dept else (ids["unit"][p["unit"]] if role == "director" else None)
            if role == "hod" and _one(conn, "SELECT 1 FROM users WHERE dept_id = %s AND role = 'hod' AND is_active", (dept,)):
                raise ImportProblem([f"'{p['username']}': that department already has a head in the database"])
            row = _one(conn, "INSERT INTO users(username, full_name, designation, password_hash, role, branch_id, dept_id, "
                             "must_change_password) VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id",
                       (p["username"], p.get("full_name") or None, p.get("designation") or None,
                        hash_password(password_for(p["username"])), role, unit, dept, require_change))
            stats["people"] += 1
        ids["user"][p["username"]] = row["id"]

    for pr in spec["projects"]:
        owner = ids["dept"][pr["department"]]
        row = _one(conn, "SELECT id FROM projects WHERE owner_dept_id = %s AND name = %s", (owner, pr["name"]))
        if not row:
            row = _one(conn, "INSERT INTO projects(external_id, name, owner_dept_id, description) VALUES (%s,%s,%s,%s) "
                             "RETURNING id", (pr.get("reference"), pr["name"], owner, pr.get("description")))
            stats["projects"] += 1
        ids["project"][pr["key"]] = row["id"]
        for partner in pr.get("partners") or []:
            if partner != pr["department"]:
                conn.execute("INSERT INTO project_departments(project_id, dept_id) VALUES (%s,%s) ON CONFLICT DO NOTHING",
                             (row["id"], ids["dept"][partner]))
        for m in pr.get("team") or []:
            conn.execute("INSERT INTO project_members(project_id, user_id, role, cleared) VALUES (%s,%s,%s,%s) "
                         "ON CONFLICT DO NOTHING",
                         (row["id"], ids["user"][m["username"]], m.get("role", "member"), _flag(m.get("cleared"))))

    for g in spec["grants"]:
        kind, key = next(iter(g["to"].items()))
        gtype = {"department": "dept", "unit": "branch", "person": "user"}[kind]
        target = ids[{"department": "dept", "unit": "unit", "person": "user"}[kind]][key]
        grantor, project = ids["dept"][g["from"]], ids["project"].get(g.get("project"))
        if _one(conn, "SELECT 1 FROM grants WHERE grantor_dept_id = %s AND grantee_type = %s AND grantee_id = %s "
                      "AND project_id IS NOT DISTINCT FROM %s AND revoked_at IS NULL", (grantor, gtype, target, project)):
            continue
        expires = datetime.now(timezone.utc) + timedelta(days=float(g["days"])) if g.get("days") else None
        author = _actor(conn, grantor)
        create_grant_row(conn, author["id"], grantor, gtype, target, project, g.get("level", "internal"), expires)
        stats["grants"] += 1
    return ids


def run(spec: dict, password, *, require_change: bool = False, replace: bool = False,
        keep_only: Optional[str] = None, actor_id: Optional[str] = None, documents: bool = True,
        log: Callable[[str], None] = lambda _: None) -> dict:
    """Import a folder already checked by read(). The structure is all-or-nothing (including the emptying asked for
    with replace=True); documents are then added one at a time, and a rerun continues where it stopped.

    password: one first password for every new account, or a function sign-in name -> password.
    keep_only: with replace, remove every other headquarters account too, keeping just this user id."""
    password_for = password if callable(password) else (lambda _: password)
    if not callable(password) and len(password) < 8:
        raise ImportProblem(["the password needs at least 8 characters"])
    stats = {"units": 0, "departments": 0, "people": 0, "projects": 0, "grants": 0, "documents": 0, "failed": []}
    with db.connection() as conn:
        if replace:
            log(f"emptied: {maintenance.empty(conn, 'everything')}")
            log("activity log started afresh")
            if keep_only:
                conn.execute("DELETE FROM users WHERE id <> %s", (keep_only,))
        ids = _load_structure(conn, spec, password_for, require_change, stats)
        audit.log(conn, actor_id, "import_organisation",
                  {k: v for k, v in stats.items() if k not in ("documents", "failed")} | {"replaced": replace})
    stats["ids"] = ids
    log(f"structure: {stats['units']} units, {stats['departments']} departments, {stats['people']} people, "
        f"{stats['projects']} projects, {stats['grants']} grants added")

    for n, doc in enumerate(spec["documents"] if documents else [], 1):
        dept = ids["dept"][doc["department"]]
        path = spec["folder"] / doc["file"]
        with db.connection() as conn:
            if _one(conn, "SELECT 1 FROM documents WHERE dept_id = %s AND filename = %s", (dept, path.name)):
                continue
            actor = _actor(conn, dept)
            project = ids["project"].get(doc.get("project")) if doc.get("project") else None
            shared = _flag(doc.get("share_with_partners"))
            if shared:
                check_partner_sharing(conn, project, True)
        try:
            ingest_document(actor, dept, path.name, path.read_bytes(), default_level=Level[doc["level"].upper()],
                            shareable=not _flag(doc.get("restricted")), project_id=project,
                            doc_type=doc.get("type") or None, partner_shared=shared,
                            view_only=_flag(doc.get("view_only")))
            stats["documents"] += 1
        except IngestError as e:
            stats["failed"].append(f"{doc['file']}: {e.message}")
            if e.status == 502:                                       # the model server is down: stop, rerun later
                log("the embedding service is not answering; start Ollama and run the import again")
                break
        if n % 10 == 0:
            log(f"  documents {n}/{len(spec['documents'])}")
    return stats


def document_plan(spec: dict, ids: dict) -> List[dict]:
    """For the app: where each file listed in documents.csv belongs, once the structure exists."""
    return [{"file": d["file"], "dept_id": str(ids["dept"][d["department"]]),
             "project_id": str(ids["project"][d["project"]]) if d.get("project") else None,
             "default_level": d["level"], "shareable": not _flag(d.get("restricted")),
             "partner_shared": _flag(d.get("share_with_partners")), "view_only": _flag(d.get("view_only")),
             "doc_type": d.get("type") or None} for d in spec["documents"]]
