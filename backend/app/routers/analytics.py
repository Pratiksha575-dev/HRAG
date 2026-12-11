"""The Analyse screen. The file comes with each request, is analysed in memory and is not stored."""
from __future__ import annotations

import json
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from ..analytics import analyse, table
from ..config import get_settings
from ..deps import CurrentUser, get_current_user

router = APIRouter(prefix="/analytics", tags=["analytics"])


def _read(file: UploadFile, sheet: Optional[str], columns: Optional[str]) -> table.Table:
    limit = get_settings().max_upload_mb * 1024 * 1024
    data = file.file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"File exceeds the {get_settings().max_upload_mb} MB limit")
    try:
        changes = json.loads(columns) if columns else {}
        if not isinstance(changes, dict):
            raise ValueError
    except ValueError:
        raise HTTPException(422, "columns must be a JSON object")
    try:
        found = table.read(file.filename or "file", data, sheet)
    except table.Unreadable as e:
        raise HTTPException(422, str(e))
    table.override(found, changes)
    return found


# plain functions: the work is arithmetic, so FastAPI runs it off the event loop
@router.post("/analyse")
def analyse_file(file: UploadFile = File(...), sheet: Optional[str] = Form(None), columns: Optional[str] = Form(None),
                 measure: Optional[str] = Form(None), group: Optional[str] = Form(None),
                 user: CurrentUser = Depends(get_current_user)):
    return analyse.analyse(_read(file, sheet, columns), measure, group)
