"""Organisation profile (names and titles shown by the app) and the one-step data emptying for headquarters."""
from __future__ import annotations

import json
import secrets
import tempfile
from pathlib import Path
from typing import Dict, List, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel, Field

from .. import audit, db, import_templates, importer, maintenance, profile
from ..deps import CurrentUser, require_roles
from ..policy import Role
from ..security import verify_password

router = APIRouter(tags=["admin"])

PHRASES = {"documents": "EMPTY DOCUMENTS", "everything": "EMPTY EVERYTHING"}


@router.get("/org/profile")
def get_profile():
    """Public on purpose: the sign-in screen shows the organisation's name and emblem. Nothing else is in here."""
    with db.connection() as conn:
        return {**profile.load(conn), profile.EMBLEM_KEY: profile.load_emblem(conn)}


class EmblemIn(BaseModel):
    image: str = Field(max_length=300_000)          # data:image/png;base64,... (the client scales it down first)


@router.put("/org/emblem", status_code=204)
def put_emblem(body: EmblemIn, user: CurrentUser = Depends(require_roles(Role.HQ))):
    try:
        with db.connection() as conn:
            profile.set_emblem(conn, body.image)
            audit.log(conn, str(user.row["id"]), "profile_update", {"keys": [profile.EMBLEM_KEY]})
    except ValueError as e:
        raise HTTPException(422, str(e))
    return Response(status_code=204)


@router.delete("/org/emblem", status_code=204)
def delete_emblem(user: CurrentUser = Depends(require_roles(Role.HQ))):
    with db.connection() as conn:
        profile.set_emblem(conn, None)
        audit.log(conn, str(user.row["id"]), "profile_update", {"keys": [profile.EMBLEM_KEY]})
    return Response(status_code=204)


@router.patch("/org/profile")
def set_profile(changes: Dict[str, str], user: CurrentUser = Depends(require_roles(Role.HQ))):
    try:
        with db.connection() as conn:
            result = profile.update(conn, changes)
            audit.log(conn, str(user.row["id"]), "profile_update", {"keys": sorted(changes)})
            return result
    except ValueError as e:
        raise HTTPException(422, str(e))


class EmptyIn(BaseModel):
    mode: Literal["documents", "everything"]
    confirm: str          # the exact phrase, e.g. "EMPTY DOCUMENTS"
    password: str         # the caller's own password again


@router.post("/admin/empty-data")
def empty_data(body: EmptyIn, user: CurrentUser = Depends(require_roles(Role.HQ))):
    if body.confirm != PHRASES[body.mode]:
        raise HTTPException(400, f'To confirm, type exactly: {PHRASES[body.mode]}')
    with db.connection() as conn:
        row = conn.execute("SELECT password_hash FROM users WHERE id = %s", (user.row["id"],)).fetchone()
        if not verify_password(row["password_hash"], body.password):
            raise HTTPException(403, "Wrong password")
        counts = maintenance.empty(conn, body.mode)
        audit.log(conn, str(user.row["id"]), "empty_data", {"mode": body.mode, "removed": counts})
    return {"mode": body.mode, "removed": counts}


# ---------------------------------------------------------------- replacing the organisation with your own
IMPORT_PHRASE = "REPLACE ORGANISATION"
STRUCTURE_FILES = {"org.json", "units.csv", "departments.csv", "people.csv", "projects.csv", "teams.csv", "grants.csv",
                   "names.csv", "documents.csv"}
MAX_STRUCTURE_BYTES = 5 * 1024 * 1024
_ALPHABET = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKMNPQRSTUVWXYZ23456789"


def _temporary_password() -> str:
    return "".join(secrets.choice(_ALPHABET) for _ in range(12))


@router.get("/admin/import-templates")
def import_templates_zip(user: CurrentUser = Depends(require_roles(Role.HQ))):
    return Response(content=import_templates.zip_bytes(), media_type="application/zip",
                    headers={"Content-Disposition": 'attachment; filename="organisation_import.zip"'})


@router.post("/admin/import-organisation")
def import_organisation(
    files: List[UploadFile] = File(...),                 # the spreadsheets (and/or org.json)
    document_paths: str = Form("[]"),                    # JSON list: files present in the chosen folder
    mode: Literal["check", "apply"] = Form("check"),
    confirm: str = Form(""),
    password: str = Form(""),                            # the caller's own password again
    password_mode: Literal["unique", "shared"] = Form("unique"),
    first_password: str = Form(""),
    require_change: bool = Form(True),
    keep_other_hq: bool = Form(False),
    org_name: str = Form(""),
    org_short_name: str = Form(""),
    user: CurrentUser = Depends(require_roles(Role.HQ)),
):
    """Checks a chosen organisation folder, or REPLACES the current organisation with it: units, departments, people,
    projects, teams, grants and names. All current documents and chats are deleted. Document files are then uploaded
    by the app one at a time, using the plan returned here."""
    uid = str(user.row["id"])
    if mode == "apply":                                  # refuse early, before reading anything
        if confirm != IMPORT_PHRASE:
            raise HTTPException(400, f"To confirm, type exactly: {IMPORT_PHRASE}")
        with db.connection() as conn:
            row = conn.execute("SELECT password_hash FROM users WHERE id = %s", (uid,)).fetchone()
        if not verify_password(row["password_hash"], password):
            raise HTTPException(403, "Wrong password")
        if password_mode == "shared" and len(first_password) < 8:
            raise HTTPException(422, "The first password needs at least 8 characters")
    try:
        paths = {str(x).replace("\\", "/") for x in json.loads(document_paths)}
    except (ValueError, TypeError):
        raise HTTPException(422, "document_paths must be a JSON list")

    with tempfile.TemporaryDirectory() as tmp:
        for f in files:
            name = Path((f.filename or "").replace("\\", "/")).name.lower()      # never a path from the client
            if name not in STRUCTURE_FILES:
                continue
            data = f.file.read(MAX_STRUCTURE_BYTES + 1)
            if len(data) > MAX_STRUCTURE_BYTES:
                raise HTTPException(413, f"{name} is larger than 5 MB")
            (Path(tmp) / name).write_bytes(data)
        try:
            spec = importer.read(Path(tmp), document_paths=paths)
        except importer.ImportProblem as e:
            return {"ok": False, "problems": e.problems[:200]}
        if org_name.strip():
            spec["profile"]["org_name"] = org_name.strip()
        if org_short_name.strip():
            spec["profile"]["org_short_name"] = org_short_name.strip()
        counts = {k: len(spec[k]) for k in ("units", "departments", "people", "projects", "grants", "documents")}
        if mode == "check":
            return {"ok": True, "problems": [], "counts": counts}

        made: Dict[str, str] = {}

        def password_for(username: str) -> str:
            made[username] = first_password if password_mode == "shared" else _temporary_password()
            return made[username]

        try:
            stats = importer.run(spec, password_for, require_change=require_change, replace=True, documents=False,
                                 keep_only=None if keep_other_hq else uid, actor_id=uid)
        except importer.ImportProblem as e:
            return {"ok": False, "problems": e.problems[:200]}
        except ValueError as e:                           # e.g. an unknown name or title in names.csv
            return {"ok": False, "problems": [str(e)]}
        ids = stats.pop("ids")
        by_name = {p["username"]: p for p in spec["people"]}
        unit_names = {u["key"]: u["name"] for u in spec["units"]}
        dept_names = {d["key"]: d["name"] for d in spec["departments"]}
        accounts = [{"username": u, "password": pw, "full_name": by_name[u].get("full_name") or "",
                     "role": by_name[u]["role"],
                     "place": dept_names.get(by_name[u].get("department")) or unit_names.get(by_name[u].get("unit")) or ""}
                    for u, pw in made.items()]
        # passwords are returned once so they can be handed out; only their hashes are stored
        return {"ok": True, "problems": [], "counts": counts, "created": stats, "accounts": accounts,
                "documents": importer.document_plan(spec, ids)}
