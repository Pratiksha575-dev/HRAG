"""The Analyse screen. The file comes with each request, is analysed in memory and is not stored."""
from __future__ import annotations

import json
from typing import Optional
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile

from .. import viewer
from ..analytics import analyse, clean, compare, export, search, table
from ..config import get_settings
from ..deps import CurrentUser, get_current_user

router = APIRouter(prefix="/analytics", tags=["analytics"])


def _json(text: Optional[str], name: str, kind: type = dict):
    try:
        value = json.loads(text) if text else kind()
        if not isinstance(value, kind):
            raise ValueError
    except ValueError:
        raise HTTPException(422, f"{name} is not valid")
    return value


def _read(user: CurrentUser, file: Optional[UploadFile], document_id: Optional[UUID], sheet: Optional[str],
          columns: Optional[str]) -> table.Table:
    """The table of a file sent with the request, or of a stored document the person may download right now."""
    changes = _json(columns, "columns")
    if (file is None) == (document_id is None):
        raise HTTPException(422, "Send one file or name one stored document")
    if document_id is not None:
        try:                                    # checked on every request, before anything of the file is read
            name, data = viewer.download_document(user.row, user.policy_user, document_id, action="document_analyse")
        except viewer.ViewError as e:
            raise HTTPException(e.status, e.message)
    else:
        limit = get_settings().max_upload_mb * 1024 * 1024
        data = file.file.read(limit + 1)
        if len(data) > limit:
            raise HTTPException(413, f"File exceeds the {get_settings().max_upload_mb} MB limit")
        name = file.filename or "file"
    try:
        found = table.read(name, data, sheet)
    except table.Unreadable as e:
        raise HTTPException(422, str(e))
    table.override(found, changes)
    return found


_TYPES = {"csv": "text/csv; charset=utf-8",
          "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}


def _attachment(source: str, what: str, form: str, data: bytes) -> Response:
    name = f"{source.rsplit('.', 1)[0]} - {what}.{form}"
    return Response(data, media_type=_TYPES[form],
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})


# plain functions: the work is arithmetic, so FastAPI runs it off the event loop
@router.post("/analyse")
def analyse_file(file: Optional[UploadFile] = File(None), document_id: Optional[UUID] = Form(None),
                 sheet: Optional[str] = Form(None), columns: Optional[str] = Form(None),
                 measure: Optional[str] = Form(None), group: Optional[str] = Form(None),
                 user: CurrentUser = Depends(get_current_user)):
    found = _read(user, file, document_id, sheet, columns)
    return {**analyse.analyse(found, measure, group), "quality": clean.quality(found, found.rows)}


SHOWN = 500                 # differences and log lines sent to the screen; a download holds them all


def _cleaned(user, file, document_id, sheet, columns, rules, options):
    found = _read(user, file, document_id, sheet, columns)
    return found, clean.clean(found, _json(rules, "rules"), _json(options, "options"))


@router.post("/clean")
def clean_file(file: Optional[UploadFile] = File(None), document_id: Optional[UUID] = Form(None),
                 sheet: Optional[str] = Form(None), columns: Optional[str] = Form(None),
               rules: Optional[str] = Form(None), options: Optional[str] = Form(None),
               user: CurrentUser = Depends(get_current_user)):
    found, result = _cleaned(user, file, document_id, sheet, columns, rules, options)
    rows = result.pop("rows")
    return {**result, "columns": [{"name": c.name, "type": c.type, "role": c.role} for c in found.columns],
            "log": result["log"][:SHOWN], "preview": [[c[:80] for c in r] for r in rows[:50]],
            "truncated": found.truncated}


@router.post("/clean/download")
def clean_download(file: Optional[UploadFile] = File(None), document_id: Optional[UUID] = Form(None),
                 sheet: Optional[str] = Form(None), columns: Optional[str] = Form(None),
                   rules: Optional[str] = Form(None), options: Optional[str] = Form(None),
                   form: str = Form("xlsx", pattern="^(csv|xlsx)$"), user: CurrentUser = Depends(get_current_user)):
    found, result = _cleaned(user, file, document_id, sheet, columns, rules, options)
    header = [c.name for c in found.columns]
    data = export.to_csv(header, result["rows"]) if form == "csv" else export.to_xlsx([
        ("Cleaned", header, result["rows"]), ("Changes", ["Row", "Column", "Was", "Now", "Action"], result["log"])])
    return _attachment(found.filename, "cleaned", form, data)


def _compared(user, file, document_id, other, sheet, other_sheet, keys, ignore_case):
    first = _read(user, file, document_id, sheet, None)
    second = _read(user, other, None, other_sheet, None)
    try:
        return first, second, compare.compare(first, second, [str(k) for k in _json(keys, "keys", list)], ignore_case)
    except table.Unreadable as e:
        raise HTTPException(422, str(e))


@router.post("/compare")
def compare_files(file: Optional[UploadFile] = File(None), other: UploadFile = File(...),
                  document_id: Optional[UUID] = Form(None), sheet: Optional[str] = Form(None),
                  other_sheet: Optional[str] = Form(None), keys: Optional[str] = Form(None),
                  ignore_case: bool = Form(False), user: CurrentUser = Depends(get_current_user)):
    first, second, result = _compared(user, file, document_id, other, sheet, other_sheet, keys, ignore_case)
    return {**result, "total": len(result["differences"]), "differences": result["differences"][:SHOWN],
            "other_sheets": second.sheets, "other_sheet": second.sheet,
            "truncated": first.truncated or second.truncated}


@router.post("/compare/download")
def compare_download(file: Optional[UploadFile] = File(None), other: UploadFile = File(...),
                  document_id: Optional[UUID] = Form(None), sheet: Optional[str] = Form(None),
                     other_sheet: Optional[str] = Form(None), keys: Optional[str] = Form(None),
                     ignore_case: bool = Form(False), form: str = Form("xlsx", pattern="^(csv|xlsx)$"),
                     user: CurrentUser = Depends(get_current_user)):
    first, _, result = _compared(user, file, document_id, other, sheet, other_sheet, keys, ignore_case)
    header, rows = compare.as_rows(result)
    data = export.to_csv(header, rows) if form == "csv" else export.to_xlsx([("Differences", header, rows)])
    return _attachment(first.filename, "differences", form, data)


def _searched(user, file, document_id, sheet, columns, conditions, match, text):
    found = _read(user, file, document_id, sheet, columns)
    try:
        return found, search.search(found, _json(conditions, "conditions", list), match == "any", text or "")
    except table.Unreadable as e:
        raise HTTPException(422, str(e))


@router.post("/search")
def search_file(file: Optional[UploadFile] = File(None), document_id: Optional[UUID] = Form(None),
                 sheet: Optional[str] = Form(None), columns: Optional[str] = Form(None),
                conditions: Optional[str] = Form(None), match: str = Form("all", pattern="^(all|any)$"),
                text: Optional[str] = Form(None), user: CurrentUser = Depends(get_current_user)):
    found, rows = _searched(user, file, document_id, sheet, columns, conditions, match, text)
    return {"columns": [c.name for c in found.columns], "total": len(rows), "of": len(found.rows),
            "rows": [[c[:80] for c in r] for r in rows[:SHOWN]], "truncated": found.truncated}


@router.post("/search/download")
def search_download(file: Optional[UploadFile] = File(None), document_id: Optional[UUID] = Form(None),
                 sheet: Optional[str] = Form(None),
                    columns: Optional[str] = Form(None), conditions: Optional[str] = Form(None),
                    match: str = Form("all", pattern="^(all|any)$"), text: Optional[str] = Form(None),
                    form: str = Form("xlsx", pattern="^(csv|xlsx)$"), user: CurrentUser = Depends(get_current_user)):
    found, rows = _searched(user, file, document_id, sheet, columns, conditions, match, text)
    header = [c.name for c in found.columns]
    data = export.to_csv(header, rows) if form == "csv" else export.to_xlsx([("Results", header, rows)])
    return _attachment(found.filename, "search", form, data)
