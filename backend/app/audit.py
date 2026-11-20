from __future__ import annotations

import json
from typing import Any, Optional

from psycopg import Connection


def log(conn: Connection, user_id: Optional[str], action: str,
        detail: Optional[dict] = None, scope: Any = None, chunk_ids: Any = None) -> None:
    conn.execute(
        "INSERT INTO audit_log(user_id, action, detail, scope, chunk_ids) "
        "VALUES (%s, %s, %s, %s, %s)",
        (
            user_id,
            action,
            json.dumps(detail) if detail is not None else None,
            json.dumps(scope) if scope is not None else None,
            json.dumps(chunk_ids) if chunk_ids is not None else None,
        ),
    )
