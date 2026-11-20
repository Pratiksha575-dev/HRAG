"""Chat endpoints. All state is per user: a session is only ever readable by its owner."""
from __future__ import annotations

import json
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from .. import chat_service, db
from ..deps import CurrentUser, get_current_user

router = APIRouter(prefix="/chat", tags=["chat"])


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    session_id: Optional[UUID] = None


@router.post("")
def chat(body: ChatIn, user: CurrentUser = Depends(get_current_user)):
    if not body.message.strip():
        raise HTTPException(422, "message must not be blank")
    try:
        return chat_service.answer(user.row, user.policy_user, body.message, body.session_id)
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
    except chat_service.ChatError as e:
        raise HTTPException(e.status, e.message)

    def events():
        for ev in chat_service.answer_stream(user.row, user.policy_user, body.message, body.session_id):
            yield json.dumps(ev, default=str) + "\n"

    return StreamingResponse(events(), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@router.get("/sessions")
def list_sessions(user: CurrentUser = Depends(get_current_user)):
    with db.connection() as conn:
        return conn.execute(
            "SELECT s.id, s.created_at, "
            "(SELECT content FROM chat_messages m WHERE m.session_id = s.id AND m.role = 'user' "
            " ORDER BY m.created_at LIMIT 1) AS title "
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
    for r in rows:
        meta = r.pop("meta") or {}
        r["status"] = meta.get("status")
        r["citations"] = meta.get("citations", [])      # server-side restricted ids are never sent
        out.append(r)
    return out
