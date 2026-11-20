"""Document upload / list / delete. Heavy lifting lives in app.ingest."""
from __future__ import annotations

from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from .. import db, viewer
from ..config import get_settings
from ..deps import CurrentUser, get_current_user
from ..ingest import (LEVEL_NAMES, IngestError, can_access_dept, delete_document, ingest_document,
                      own_dept_level)
from ..policy import Level, Role

router = APIRouter(prefix="/documents", tags=["documents"])

COLS = ("d.id, d.dept_id, d.project_id, d.filename, d.doc_type, d.default_level, d.shareable, "
        "d.status, d.chunk_count, d.size_bytes, d.max_level, d.uploaded_by, d.created_at")


@router.post("", status_code=201)
async def upload(
    file: UploadFile = File(...),
    dept_id: UUID = Form(...),
    project_id: Optional[UUID] = Form(None),
    default_level: str = Form("internal"),
    shareable: bool = Form(True),
    doc_type: Optional[str] = Form(None),
    user: CurrentUser = Depends(get_current_user),
):
    level = LEVEL_NAMES.get(default_level.strip().lower())
    if level is None:
        raise HTTPException(422, "default_level must be public, internal or confidential")
    limit = get_settings().max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1)          # never buffer more than the limit (+1 to detect overflow)
    try:
        res = ingest_document(user.row, dept_id, file.filename or "upload", data,
                              default_level=level, shareable=shareable,
                              project_id=project_id, doc_type=doc_type)
    except IngestError as e:
        raise HTTPException(e.status, e.message)
    return {"id": res.document_id, "chunk_count": res.chunk_count,
            "max_level": res.max_level.name.lower(), "status": "indexed"}


@router.get("")
def list_documents(dept_id: Optional[UUID] = None, user: CurrentUser = Depends(get_current_user)):
    r = user.row
    with db.connection() as conn:
        if dept_id is not None:
            dept = conn.execute("SELECT id, branch_id FROM departments WHERE id = %s", (dept_id,)).fetchone()
            if not dept:
                raise HTTPException(404, "Department not found")
            if not can_access_dept(r, dept):
                raise HTTPException(403, "You cannot list documents of that department")
            where, args = "d.dept_id = %s", [dept_id]
        elif user.role is Role.HQ:
            where, args = "true", []
        elif user.role is Role.DIRECTOR:
            where, args = "d.dept_id IN (SELECT id FROM departments WHERE branch_id = %s)", [r["branch_id"]]
        else:
            where, args = "d.dept_id = %s", [r["dept_id"]]
        if user.role is Role.EMPLOYEE:         # hide docs holding content above the user's clearance
            where += " AND d.max_level <= %s"
            args.append(own_dept_level(r).name.lower())
        return conn.execute(f"SELECT {COLS} FROM documents d WHERE {where} ORDER BY d.created_at DESC",
                            args).fetchall()


@router.get("/{doc_id}/view")
def view(doc_id: UUID, chunk: Optional[int] = None, user: CurrentUser = Depends(get_current_user)):
    """Open a document (or a cited source) with the caller's CURRENT permissions; unreadable passages are
    returned as bare `restricted` markers, never as text."""
    try:
        return viewer.view_document(user.row, user.policy_user, doc_id, chunk)
    except viewer.ViewError as e:
        raise HTTPException(e.status, e.message)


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
    if not can_access_dept(user.row, {"id": row["dept_id"], "branch_id": branch_id}):
        raise HTTPException(404, "Document not found")
    if Level[row["max_level"].upper()] > own_dept_level(user.row):
        raise HTTPException(404, "Document not found")
    return row


@router.delete("/{doc_id}", status_code=204)
def remove(doc_id: UUID, user: CurrentUser = Depends(get_current_user)):
    try:
        delete_document(user.row, doc_id)
    except IngestError as e:
        raise HTTPException(e.status, e.message)
