"""Document upload / list / delete / partner sharing. Heavy lifting lives in app.ingest."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel

from .. import access, db, viewer
from ..access import can_access_dept, is_project_confidential, subtree
from ..config import get_settings
from ..deps import CurrentUser, get_current_user
from ..ingest import (LEVEL_NAMES, IngestError, delete_document, ingest_document, own_dept_level, set_partner_sharing,
                      set_view_only)
from ..parsing import UnsupportedFile, extract_text
from ..policy import Level, Role

router = APIRouter(prefix="/documents", tags=["documents"])

COLS = ("d.id, d.dept_id, d.project_id, d.filename, d.doc_type, d.default_level, d.shareable, "
        "d.partner_shared, d.view_only, d.status, d.chunk_count, d.size_bytes, d.max_level, d.uploaded_by, d.created_at")


class SharingIn(BaseModel):
    partner_shared: bool


class ViewOnlyIn(BaseModel):
    view_only: bool


@router.post("", status_code=201)
async def upload(
    file: UploadFile = File(...),
    dept_id: UUID = Form(...),
    project_id: Optional[UUID] = Form(None),
    default_level: str = Form("internal"),
    shareable: bool = Form(True),
    partner_shared: bool = Form(False),
    doc_type: Optional[str] = Form(None),
    view_only: bool = Form(False),
    labelled_text: Optional[str] = Form(None),
    user: CurrentUser = Depends(get_current_user),
):
    level = LEVEL_NAMES.get(default_level.strip().lower())
    if level is None:
        raise HTTPException(422, f"default_level must be one of: {', '.join(LEVEL_NAMES)}")
    limit = get_settings().max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1)          # never buffer more than the limit (+1 to detect overflow)
    try:
        res = ingest_document(user.row, dept_id, file.filename or "upload", data,
                              default_level=level, shareable=shareable,
                              project_id=project_id, doc_type=doc_type, partner_shared=partner_shared, view_only=view_only,
                              labelled_text=labelled_text)
    except IngestError as e:
        raise HTTPException(e.status, e.message)
    return {"id": res.document_id, "chunk_count": res.chunk_count,
            "max_level": res.max_level.name.lower(), "status": "indexed"}


MAX_LABELLING_CHARS = 1_000_000


@router.post("/extract")
async def extract(file: UploadFile = File(...), user: CurrentUser = Depends(get_current_user)):
    """The text the server reads from a file, so a person can mark paragraphs of ANY file type (PDF, Word, Excel,
    PowerPoint...) before uploading it. Nothing is stored. Pictures are not described here: that takes a model."""
    limit = get_settings().max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"File exceeds the {get_settings().max_upload_mb} MB limit")
    try:
        text = extract_text(file.filename or "upload", data)
    except UnsupportedFile as e:
        raise HTTPException(415, str(e))
    except Exception as e:  # noqa: BLE001 - corrupt file
        raise HTTPException(422, f"Could not read the file: {type(e).__name__}")
    if not text.strip():
        raise HTTPException(422, "The file contains no text")
    if len(text) > MAX_LABELLING_CHARS:
        raise HTTPException(413, "This file is too long to label by hand here: label it as a whole, or split it")
    return {"text": text}


@router.get("")
def list_documents(dept_id: Optional[UUID] = None, user: CurrentUser = Depends(get_current_user)):
    """Documents of the caller's own area, plus (without a dept filter) those shared with them as project partners.
    Employees do not see documents holding content above their level."""
    r = user.row
    with db.connection() as conn:
        args: list = []
        if dept_id is not None:
            dept = conn.execute("SELECT id, branch_id FROM departments WHERE id = %s", (dept_id,)).fetchone()
            if not dept:
                raise HTTPException(404, "Department not found")
            if not can_access_dept(conn, r, dept):
                raise HTTPException(403, "You cannot list documents of that department")
            where, args = "d.dept_id = %s", [dept_id]
        elif user.role is Role.HQ:
            where = "true"
        elif user.role is Role.DIRECTOR:
            where = "d.dept_id IN (SELECT id FROM departments WHERE branch_id = ANY(%s::uuid[]))"
            args = [list(subtree(conn, r["branch_id"]))]
        else:
            where, args = "d.dept_id = %s", [r["dept_id"]]
        if user.role is Role.EMPLOYEE:         # hide docs holding content above the user's clearance ...
            cleared = [x["project_id"] for x in conn.execute(
                "SELECT project_id FROM project_members WHERE user_id = %s AND (role = 'pi' OR cleared)", (r["id"],))]
            where = f"({where}) AND (d.max_level <= %s OR d.project_id = ANY(%s::uuid[]))"   # ... except own projects
            args += [own_dept_level(r).name.lower(), cleared]
        if dept_id is None and user.role is not Role.HQ:
            places, _, _ = access.load_org(conn)
            scopes = access.scopes_for(conn, user.policy_user, places, datetime.now(timezone.utc))
            for s in scopes:
                if s.partner_only:
                    for pid in s.project_ids:
                        where = f"({where}) OR (d.partner_shared AND d.shareable AND d.dept_id = %s AND d.project_id = %s)"
                        args += [s.leaf_id, pid]
        return conn.execute(f"SELECT {COLS} FROM documents d WHERE {where} ORDER BY d.created_at DESC",
                            args).fetchall()


@router.get("/shared")
def list_shared(user: CurrentUser = Depends(get_current_user)):
    """Other departments' documents that were shared with the caller or belong to a project they take part in."""
    return viewer.shared_documents(user.row, user.policy_user)


@router.get("/project-counts")
def project_counts(user: CurrentUser = Depends(get_current_user)):
    """How many files of each project the caller can read, for marking projects with none."""
    return viewer.project_file_counts(user.row, user.policy_user)


@router.get("/{doc_id}/view")
def view(doc_id: UUID, chunk: Optional[int] = None, user: CurrentUser = Depends(get_current_user)):
    """Open a document (or a cited source) with the caller's CURRENT permissions; unreadable passages are
    returned as bare `restricted` markers, never as text."""
    try:
        return viewer.view_document(user.row, user.policy_user, doc_id, chunk)
    except viewer.ViewError as e:
        raise HTTPException(e.status, e.message)


@router.get("/{doc_id}/download")
def download(doc_id: UUID, user: CurrentUser = Depends(get_current_user)):
    """The original file, only for someone who may read all of it right now (see app/viewer.py)."""
    try:
        filename, data = viewer.download_document(user.row, user.policy_user, doc_id)
    except viewer.ViewError as e:
        raise HTTPException(e.status, e.message)
    return Response(content=data, media_type="application/octet-stream",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}",
                             "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"})


@router.patch("/{doc_id}/view-only")
def view_only_setting(doc_id: UUID, body: ViewOnlyIn, user: CurrentUser = Depends(get_current_user)):
    try:
        set_view_only(user.row, doc_id, body.view_only)
    except IngestError as e:
        raise HTTPException(e.status, e.message)
    return {"id": str(doc_id), "view_only": body.view_only}


@router.get("/{doc_id}")
def get_document(doc_id: UUID, user: CurrentUser = Depends(get_current_user)):
    with db.connection() as conn:
        row = conn.execute(
            f"SELECT {COLS}, dp.branch_id FROM documents d JOIN departments dp ON dp.id = d.dept_id "
            "WHERE d.id = %s", (doc_id,)).fetchone()
        # 404 (not 403) for anything the caller may not see, so existence is not revealed
        if row is None:
            raise HTTPException(404, "Document not found")
        branch_id = row.pop("branch_id")
        if not can_access_dept(conn, user.row, {"id": row["dept_id"], "branch_id": branch_id}):
            raise HTTPException(404, "Document not found")
        if (Level[row["max_level"].upper()] > own_dept_level(user.row)
                and not is_project_confidential(conn, user.row, row["project_id"], row["dept_id"])):
            raise HTTPException(404, "Document not found")
    return row


@router.patch("/{doc_id}/sharing")
def sharing(doc_id: UUID, body: SharingIn, user: CurrentUser = Depends(get_current_user)):
    """Tick or untick "share with project partners"."""
    try:
        set_partner_sharing(user.row, doc_id, body.partner_shared)
    except IngestError as e:
        raise HTTPException(e.status, e.message)
    return {"id": str(doc_id), "partner_shared": body.partner_shared}


@router.delete("/{doc_id}", status_code=204)
def remove(doc_id: UUID, user: CurrentUser = Depends(get_current_user)):
    try:
        delete_document(user.row, doc_id)
    except IngestError as e:
        raise HTTPException(e.status, e.message)
