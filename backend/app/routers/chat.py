"""Chat endpoints. All state is per user: a session is only ever readable by its owner."""
from __future__ import annotations

import json
from typing import List, Literal, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator

from .. import audit, chat_service, db
from ..deps import CurrentUser, get_current_user

router = APIRouter(prefix="/chat", tags=["chat"])


class Focus(BaseModel):
    """Ask about one document or one project only (the picker above the question box)."""
    kind: Literal["document", "project"]
    id: UUID


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    session_id: Optional[UUID] = None
    focus: Optional[List[Focus]] = Field(default=None, max_length=20)      # any mix of documents and projects

    @field_validator("focus", mode="before")
    @classmethod
    def _one_or_many(cls, v):
        return [v] if isinstance(v, dict) else v


@router.post("")
def chat(body: ChatIn, user: CurrentUser = Depends(get_current_user)):
    if not body.message.strip():
        raise HTTPException(422, "message must not be blank")
    try:
        focus = chat_service.resolve_focus(user.row, user.policy_user, [f.model_dump() for f in body.focus] if body.focus else None)
        return chat_service.answer(user.row, user.policy_user, body.message, body.session_id, focus)
    except chat_service.ChatError as e:
        raise HTTPException(e.status, e.message)


@router.post("/stream")
def chat_stream(body: ChatIn, user: CurrentUser = Depends(get_current_user)):
    """Same as POST /chat but streamed as newline-delimited JSON events:
    stage / sources / token / final (the guard-verified answer; replaces the draft tokens) / error."""
    if not body.message.strip():
        raise HTTPException(422, "message must not be blank")
    try:
        chat_service.check_session(user.row["id"], body.session_id)
        focus = chat_service.resolve_focus(user.row, user.policy_user, [f.model_dump() for f in body.focus] if body.focus else None)
    except chat_service.ChatError as e:
        raise HTTPException(e.status, e.message)

    def events():
        for ev in chat_service.answer_stream(user.row, user.policy_user, body.message, body.session_id, focus):
            yield json.dumps(ev, default=str) + "\n"

    return StreamingResponse(events(), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@router.get("/suggestions")
def suggestions(user: CurrentUser = Depends(get_current_user)):
    """Opening questions, built only from documents the caller may read."""
    with db.connection() as conn:
        return {"suggestions": chat_service.starters_for(conn, user.row, user.policy_user)}


class TitleIn(BaseModel):
    title: str = Field(max_length=120)                 # empty: back to the first question


def _own_session(conn, session_id, user: CurrentUser) -> None:
    """Somebody else's conversation is "not found", whoever asks: a chat belongs to one person."""
    if not conn.execute("SELECT 1 FROM chat_sessions WHERE id = %s AND user_id = %s",
                        (session_id, user.row["id"])).fetchone():
        raise HTTPException(404, "Chat session not found")


@router.patch("/sessions/{session_id}")
def rename_session(session_id: UUID, body: TitleIn, user: CurrentUser = Depends(get_current_user)):
    title = " ".join(body.title.split()) or None
    with db.connection() as conn:
        _own_session(conn, session_id, user)
        conn.execute("UPDATE chat_sessions SET title = %s WHERE id = %s", (title, session_id))
        audit.log(conn, str(user.row["id"]), "chat_rename", {"session_id": str(session_id)})
    return {"id": session_id, "title": title}


@router.delete("/sessions/{session_id}", status_code=204)
def delete_session(session_id: UUID, user: CurrentUser = Depends(get_current_user)):
    """Removes the conversation and its messages. Access requests already sent from it stay."""
    with db.connection() as conn:
        _own_session(conn, session_id, user)
        conn.execute("DELETE FROM chat_sessions WHERE id = %s", (session_id,))
        audit.log(conn, str(user.row["id"]), "chat_delete", {"session_id": str(session_id)})
    return Response(status_code=204)


@router.delete("/sessions/{session_id}/messages/{message_id}")
def delete_exchange(session_id: UUID, message_id: UUID, and_later: bool = False,
                    user: CurrentUser = Depends(get_current_user)):
    """Removes one question with its reply (either message names the pair). With and_later, everything after it goes
    too: that is how a question is edited, and the conversation is kept for the new wording."""
    with db.connection() as conn:
        _own_session(conn, session_id, user)
        # the two messages of an exchange are written in one transaction, so they carry the same time
        at = conn.execute("SELECT created_at FROM chat_messages WHERE id = %s AND session_id = %s",
                          (message_id, session_id)).fetchone()
        if not at:
            raise HTTPException(404, "Chat message not found")
        conn.execute(f"DELETE FROM chat_messages WHERE session_id = %s AND created_at {'>=' if and_later else '='} %s",
                     (session_id, at["created_at"]))
        emptied = not and_later and not conn.execute("SELECT 1 FROM chat_messages WHERE session_id = %s",
                                                     (session_id,)).fetchone()
        if emptied:
            conn.execute("DELETE FROM chat_sessions WHERE id = %s", (session_id,))
        audit.log(conn, str(user.row["id"]), "chat_message_delete",
                  {"session_id": str(session_id), "and_later": and_later})
    return {"session_deleted": emptied}


@router.get("/sessions")
def list_sessions(user: CurrentUser = Depends(get_current_user)):
    with db.connection() as conn:
        return conn.execute(
            "SELECT s.id, s.created_at, "
            "COALESCE(s.title, (SELECT content FROM chat_messages m WHERE m.session_id = s.id AND m.role = 'user' "
            " ORDER BY m.created_at LIMIT 1)) AS title "
            "FROM chat_sessions s WHERE s.user_id = %s ORDER BY s.created_at DESC LIMIT 100",
            (user.row["id"],)).fetchall()


@router.get("/sessions/{session_id}")
def get_session(session_id: UUID, user: CurrentUser = Depends(get_current_user)):
    with db.connection() as conn:
        if not conn.execute("SELECT 1 FROM chat_sessions WHERE id = %s AND user_id = %s",
                            (session_id, user.row["id"])).fetchone():
            raise HTTPException(404, "Chat session not found")
        rows = conn.execute("SELECT id, role, content, meta, created_at FROM chat_messages "
                            "WHERE session_id = %s ORDER BY created_at, role DESC", (session_id,)).fetchall()
    out = []
    with db.connection() as conn:
        names = {str(d["id"]): d["display"] for d in conn.execute(
            "SELECT d.id, b.name || ' / ' || d.name AS display FROM departments d "
            "JOIN branches b ON b.id = d.branch_id").fetchall()}
    for r in rows:
        meta = r.pop("meta") or {}
        r["status"] = meta.get("status")
        # department DISPLAY NAMES only (never ids): the same thing the live answer showed
        r["restricted_depts"] = sorted(names[i] for i in meta.get("restricted_dept_ids", []) if i in names)
        r["citations"] = meta.get("citations", [])      # server-side restricted ids are never sent
        r["charts"], r["note"] = meta.get("charts", []), meta.get("note", "")
        out.append(r)
    return out
