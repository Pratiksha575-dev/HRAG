"""Activity-log entries in plain words. The log itself stores ids; this turns each entry into a sentence and a few short
facts, looking names up as needed. It adds no document text and no question text (the log holds neither), figures that
the safety check refused are not repeated, and a document's file name is looked up only for someone who manages its
department (headquarters: all)."""
from __future__ import annotations

from typing import Any, List, Mapping, Optional, Set

from psycopg import Connection

from .access import unit_path_sql

OUTCOMES = {"answered": "answered", "restricted": "restricted", "no_match": "nothing found",
            "guard_blocked": "withheld by the safety check", "general": "general knowledge", "smalltalk": "small talk",
            "listing": "listed shared documents"}
FIELDS = {"full_name": "full name", "designation": "job title", "username": "sign-in name", "new_password": "password",
          "require_change": "must change password", "is_active": "active", "name": "name", "code": "short code",
          "audit_wide": "activity-log access", "parent_id": "position", "external_id": "reference",
          "about": "description", "town": "location"}
# Wherever a person, a unit or a department is named, it comes with where it stands: "Cluster / Laboratory / Department"
_TABLES = {
    "user": ("SELECT COALESCE(u.full_name, u.username) || COALESCE(' (' || COALESCE("
             f"{unit_path_sql('u.branch_id')} || ' / ' || ud.name, {unit_path_sql('u.branch_id')}) || ')', '') AS n "
             "FROM users u LEFT JOIN departments ud ON ud.id = u.dept_id WHERE u.id = %s"),
    "department": (f"SELECT {unit_path_sql('d.branch_id')} || ' / ' || d.name AS n FROM departments d WHERE d.id = %s"),
    "unit": f"SELECT {unit_path_sql('ub.id')} AS n FROM branches ub WHERE ub.id = %s",
    "project": "SELECT name AS n FROM projects WHERE id = %s",
    # people are also found by sign-in name (the account was just made, so its id is not in the record)
    "username": ("SELECT COALESCE(u.full_name, u.username) || COALESCE(' (' || COALESCE("
                 f"{unit_path_sql('u.branch_id')} || ' / ' || ud.name, {unit_path_sql('u.branch_id')}) || ')', '') AS n "
                 "FROM users u LEFT JOIN departments ud ON ud.id = u.dept_id WHERE u.username = %s"),
    # a requested account: the name, the job title asked for and where the person would work
    "account_request": ("SELECT r.full_name || COALESCE(' (' || NULLIF(r.designation, '') || ')', '') || COALESCE(' in ' || "
                        f"COALESCE({unit_path_sql('r.branch_id')} || ' / ' || rd.name, {unit_path_sql('r.branch_id')}), '') AS n "
                        "FROM account_requests r LEFT JOIN departments rd ON rd.id = r.dept_id WHERE r.id = %s"),
}


def _count(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


class Describer:
    def __init__(self, conn: Connection, labels: Mapping[str, str], managed: Optional[Set[str]]):
        """`managed`: ids of departments whose file names the reader may look up; None means all."""
        self.conn, self.labels, self.managed, self.cache = conn, labels, managed, {}

    def _row(self, query: str, key: Any) -> Optional[dict]:
        if key is None:
            return None
        if (query, str(key)) not in self.cache:
            self.cache[(query, str(key))] = self.conn.execute(query, (str(key),)).fetchone()
        return self.cache[(query, str(key))]

    def name(self, kind: str, key: Any) -> str:
        row = self._row(_TABLES[kind], key)
        if row:
            return row["n"]
        return {"user": "a removed account", "department": f"a removed {self.labels['unit_department'].lower()}",
                "unit": "a removed unit", "project": "a removed project",
                "username": "a removed account", "account_request": "a removed request"}[kind]

    def level(self, value: Optional[str]) -> str:
        return self.labels.get(f"level_{value}", value or "")

    def role(self, value: Optional[str]) -> str:
        return "head of a unit" if value == "director" else self.labels.get(f"role_{value}", value or "")

    def document(self, d: Mapping) -> str:
        if d.get("filename"):
            return f"“{d['filename']}”"
        row = self._row("SELECT filename, dept_id::text AS dept FROM documents WHERE id = %s", d.get("document_id"))
        if not row:
            return "a document that has since been removed"
        if self.managed is None or row["dept"] in self.managed:
            return f"“{row['filename']}”"
        return f"a document of {self.name('department', row['dept'])}"

    def grantee(self, kind: Optional[str], key: Any) -> str:
        return self.name({"dept": "department", "branch": "unit", "user": "user"}.get(kind or "", "department"), key)

    def describe(self, action: str, d: Mapping, chunks: int) -> dict:
        """{"summary": sentence following the person's name, "facts": [...], "tone": info | good | warn}"""
        facts: List[str] = []
        tone = "info"
        dept = lambda key="dept_id": self.name("department", d.get(key))
        project = lambda: self.name("project", d.get("project_id"))
        changed = lambda: ", ".join(FIELDS.get(f, f.replace("_", " ")) for f in d.get("fields", d.get("keys", [])))
        if action == "login":
            text = "Signed in"
        elif action == "login_failed":
            text, tone = f"Failed sign-in for the name “{d.get('username', '')}”", "warn"
        elif action == "password_change":
            text = "Changed their own password"
        elif action == "password_change_failed":
            text, tone = "Tried to change a password with the wrong current password", "warn"
        elif action == "password_reset":
            text, tone = f"Password of “{d.get('username', '')}” was reset on the server", "warn"
        elif action == "query":
            status = d.get("status", "")
            if status == "smalltalk" and d.get("about") == "organisation":
                text = "Asked the assistant about the organisation"
            elif status == "smalltalk":
                text = "Greeted the assistant or asked it for help"
            else:
                text = f"Asked a question: {OUTCOMES.get(status, status)}"
                tone = {"answered": "good", "restricted": "warn", "guard_blocked": "warn"}.get(status, "info")
                if chunks:
                    facts.append(f"{_count(chunks, 'passage')} used")
                if d.get("restricted_depts"):
                    facts.append(f"restricted information in {_count(d['restricted_depts'], self.labels['unit_department'].lower())}")
                if d.get("guard_reasons") and status != "guard_blocked":
                    facts.append("safety check left part of the draft out")
                if d.get("dropped_by_second_check"):
                    facts.append(f"{d['dropped_by_second_check']} stopped by the second access check")
                seconds = (d.get("retrieval_ms", 0) + d.get("generation_ms", 0)) / 1000
                if seconds >= 1:
                    facts.append(f"{seconds:.0f} s")
        elif action == "chat_rename":
            text = "Renamed one of their conversations"
        elif action == "chat_delete":
            text = "Deleted one of their conversations"
        elif action == "chat_message_delete":
            text = ("Edited a question in a conversation" if d.get("and_later")
                    else "Removed a question and its reply from a conversation")
        elif action == "reindex":
            text = "Stored documents were processed again on the server"
            facts.append(_count(d.get("documents", 0), "document"))
            if d.get("skipped") or d.get("failed"):
                facts.append(f"{d.get('skipped', 0) + d.get('failed', 0)} left as they were")
        elif action == "upload":
            text, tone = f"Uploaded {self.document(d)} to {dept()}", "good"
            if d.get("chunks"):
                facts.append(_count(d["chunks"], "passage"))
            facts += [f"{self.level(k)}: {v}" for k, v in (d.get("by_level") or {}).items() if v]
            if d.get("dept_only_chunks"):
                facts.append(f"{self.labels['flag_restricted']}: {d['dept_only_chunks']}")
        elif action == "document_view":
            text = f"Opened {self.document(d)}"
            if d.get("passages_shown") is not None:
                facts.append(f"{_count(d['passages_shown'], 'passage')} shown")
        elif action == "document_delete":
            text, tone = f"Deleted {self.document(d)} from {dept()}", "warn"
        elif action == "document_download":
            text = f"Downloaded {self.document(d)}"
        elif action == "document_download_refused":
            text, tone = f"Was refused a download of {self.document(d)}", "warn"
        elif action == "document_analyse":
            text = f"Analysed {self.document(d)}"
        elif action == "document_analyse_refused":
            text, tone = f"Was refused an analysis of {self.document(d)}", "warn"
        elif action == "document_view_only":
            text = f"{'Made' if d.get('view_only') else 'Allowed downloads of'} {self.document(d)}" + \
                   (" view only" if d.get("view_only") else "")
        elif action == "document_partner_sharing":
            text = f"{'Shared' if d.get('partner_shared') else 'Stopped sharing'} {self.document(d)} with project partners"
        elif action == "project_create":
            text, tone = f"Created the project “{d.get('name', '')}” in {dept('owner_dept_id')}", "good"
            if d.get("participants"):
                facts.append(_count(len(d["participants"]), "partner"))
        elif action == "project_update":
            text = f"Edited the project “{project()}”"
            facts.append(f"changed: {changed()}")
        elif action in ("project_partner_add", "project_partner_remove"):
            added = action.endswith("add")
            text = f"{'Added' if added else 'Removed'} {dept()} {'as a partner of' if added else 'from'} the project “{project()}”"
            if d.get("revoked_grants"):
                facts.append(f"{_count(len(d['revoked_grants']), 'grant')} revoked with it")
        elif action == "cowork_invite":
            text = f"Invited {dept()} to co-work on the project “{project()}”"
            if d.get("offer_level"):
                facts.append(f"offered project documents up to {self.level(d['offer_level'])}")
        elif action == "cowork_request":
            text = f"Asked for {dept()} to co-work on the project “{project()}”"
        elif action == "cowork_decide":
            yes = d.get("accepted")
            tone = "good" if yes else "warn"
            if d.get("kind") == "invite":
                text = f"{'Accepted' if yes else 'Declined'} the invitation for {dept()} to co-work on “{project()}”"
            else:
                text = f"{'Approved' if yes else 'Declined'} the request of {dept()} to co-work on “{project()}”"
        elif action == "cowork_withdraw":
            text = (f"Withdrew the {'invitation' if d.get('kind') == 'invite' else 'request'} about {dept()} "
                    f"co-working on “{project()}”")
        elif action == "cowork_open":
            text = f"{'Opened' if d.get('open') else 'Closed'} the project “{project()}” {'to' if d.get('open') else 'to further'} co-working requests"
        elif action == "project_member_set":
            text = f"Put {self.name('user', d.get('target'))} on the team of “{project()}”"
            facts.append(self.labels["role_pi"] if d.get("role") == "pi" else "member")
            if d.get("cleared"):
                facts.append(f"cleared for {self.level('confidential')}")
        elif action == "project_member_remove":
            text = f"Removed {self.name('user', d.get('target'))} from the team of “{project()}”"
        elif action == "grant_create":
            text, tone = f"Shared content of {dept('grantor_dept_id')} with {self.grantee(d.get('grantee_type'), d.get('grantee_id'))}", "good"
            facts.append(f"up to {self.level(d.get('max_level'))}")
            facts.append(f"project “{project()}” only" if d.get("project_id") else "all shareable content")
            facts.append(f"until {d['expires_at'][:10]}" if d.get("expires_at") else "no end date")
        elif action == "grant_revoke":
            g = self._row("SELECT grantor_dept_id, grantee_type, grantee_id FROM grants WHERE id = %s", d.get("grant_id"))
            text, tone = ("Revoked a grant" if not g else
                          f"Revoked the sharing of {self.name('department', g['grantor_dept_id'])} content with "
                          f"{self.grantee(g['grantee_type'], g['grantee_id'])}"), "warn"
        elif action == "access_request_create":
            text = f"Asked {dept('target_dept_id')} for access"
            if d.get("project_id"):
                facts.append(f"project “{project()}” only")
        elif action == "access_request_decide":
            r = self._row("SELECT requester_id, target_dept_id FROM access_requests WHERE id = %s", d.get("request_id"))
            verb, tone = ("Approved", "good") if d.get("approved") else ("Refused", "warn")
            text = f"{verb} an access request" if not r else \
                f"{verb} the request of {self.name('user', r['requester_id'])} to read {self.name('department', r['target_dept_id'])}"
            if d.get("effect") == "clearance_raised":
                facts.append("clearance raised")
        elif action == "account_request_create":
            r = self._row(_TABLES["account_request"], d.get("request_id"))
            text = f"Asked for a new account{' for ' + r['n'] if r else ''}"
            facts.append(self.role(d.get("role")))
        elif action == "account_request_decide":
            r = self._row(_TABLES["account_request"], d.get("request_id"))
            approved = str(d.get("result", "")).startswith("approv")
            text, tone = (f"{'Approved' if approved else 'Rejected'} the account request"
                          f"{' for ' + r['n'] if r else ''}"), "good" if approved else "warn"
        elif action == "user_create":
            who = self._row(_TABLES["username"], d.get("username"))
            text, tone = (f"Created the account “{d.get('username', '')}”" + (f" for {who['n']}" if who else "")), "good"
            facts.append(self.role(d.get("role")))
        elif action == "user_update":
            text = f"Edited the account of {self.name('user', d.get('target'))}"
            facts.append(f"changed: {changed()}")
        elif action == "user_set_active":
            on = d.get("is_active")
            text, tone = f"{'Activated' if on else 'Deactivated'} the account of {self.name('user', d.get('target'))}", \
                "good" if on else "warn"
        elif action == "user_set_clearance":
            who = self.name("user", d.get("target"))
            raised = d.get("to") == "confidential"
            text = f"Cleared {who} for {self.level('confidential')}" if raised else f"Reset the clearance of {who}"
            tone = "warn" if raised else "info"
            if d.get("via_access_request"):
                facts.append("by approving an access request")
        elif action == "branch_create":
            text = f"Added the unit “{d.get('name', '')}”"
        elif action == "branch_update":
            text = f"Edited the unit “{self.name('unit', d.get('unit_id'))}”"
            facts.append(f"changed: {changed()}")
        elif action == "branch_delete":
            text, tone = "Deleted an empty unit", "warn"
        elif action == "department_create":
            text = f"Added the {self.labels['unit_department'].lower()} “{d.get('name', '')}” in {self.name('unit', d.get('branch_id'))}"
        elif action == "department_update":
            text = f"Edited {dept()}"
            facts.append(f"changed: {changed()}")
        elif action == "department_delete":
            text, tone = f"Deleted the {self.labels['unit_department'].lower()} “{d.get('name', '')}”", "warn"
        elif action == "profile_update":
            text = "Changed the organisation's names, titles or emblem"
            facts.append(changed())
        elif action == "empty_data":
            text, tone = ("Emptied all documents and chats" if d.get("mode") == "documents" else "Emptied all data"), "warn"
            facts.append("the activity log was started afresh")
        elif action == "import_organisation":
            text, tone = ("Replaced the organisation by importing a new one" if d.get("replaced")
                          else "Imported organisation data"), "warn"
            facts += [f"{d[k]} {k}" for k in ("units", "departments", "people", "projects") if d.get(k)]
        else:
            text = action.replace("_", " ").capitalize()
        return {"summary": text, "facts": [f for f in facts if f], "tone": tone}
