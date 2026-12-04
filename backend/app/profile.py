"""The organisation profile: every name and title the user interface shows comes from here (or from the unit,
department and user records), so any organisation can rename things without changing code."""
from __future__ import annotations

import base64
import binascii
from typing import Dict, Optional

# neutral defaults; an organisation overrides any of them (stored in org_settings)
DEFAULTS: Dict[str, str] = {
    "org_name": "My Organisation",
    "org_short_name": "HRAG",
    "org_tagline": "Secure answers from your own documents",
    "unit_headquarters": "Headquarters",
    "unit_cluster": "Research Cluster",
    "unit_laboratory": "Laboratory",
    "unit_department": "Department",
    "role_hq": "Director General",
    "role_director_cluster": "Director General (Cluster)",
    "role_director_laboratory": "Laboratory Director",
    "role_director_headquarters": "Director",
    "role_hod": "Department Head",
    "role_employee": "Staff",
    "role_pi": "Principal Investigator",
    "level_public": "Institute-wide",
    "level_cluster": "Cluster",
    "level_lab": "Laboratory",
    "level_internal": "Department",
    "level_confidential": "Confidential",
    "flag_restricted": "Department restricted",
    "flag_partner_shared": "Share with project partners",
}
MAX_LEN = 120

EMBLEM_KEY = "org_emblem"          # stored beside the names, but set through its own checked endpoint
MAX_EMBLEM_BYTES = 200 * 1024
_IMAGE_TYPES = {"data:image/png;base64,": b"\x89PNG\r\n\x1a\n", "data:image/jpeg;base64,": b"\xff\xd8\xff"}


def load_emblem(conn) -> str:
    row = conn.execute("SELECT value FROM org_settings WHERE key = %s", (EMBLEM_KEY,)).fetchone()
    return row["value"] if row else ""


def set_emblem(conn, data_uri: Optional[str]) -> None:
    """Store (or with None remove) the organisation's emblem. Only real PNG or JPEG images are accepted."""
    if data_uri is None:
        conn.execute("DELETE FROM org_settings WHERE key = %s", (EMBLEM_KEY,))
        return
    for prefix, magic in _IMAGE_TYPES.items():
        if data_uri.startswith(prefix):
            try:
                raw = base64.b64decode(data_uri[len(prefix):], validate=True)
            except (binascii.Error, ValueError):
                break
            if not raw.startswith(magic):
                break
            if len(raw) > MAX_EMBLEM_BYTES:
                raise ValueError("The emblem is larger than 200 KB")
            conn.execute("INSERT INTO org_settings(key, value) VALUES (%s, %s) "
                         "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value", (EMBLEM_KEY, data_uri))
            return
    raise ValueError("The emblem must be a PNG or JPEG image")


def load(conn) -> Dict[str, str]:
    out = dict(DEFAULTS)
    for r in conn.execute("SELECT key, value FROM org_settings").fetchall():
        if r["key"] in out:
            out[r["key"]] = r["value"]
    return out


def update(conn, changes: Dict[str, str]) -> Dict[str, str]:
    """Set or reset (empty string) labels. Raises ValueError for unknown keys or over-long values."""
    unknown = sorted(set(changes) - set(DEFAULTS))
    if unknown:
        raise ValueError(f"Unknown setting(s): {', '.join(unknown)}")
    for key, value in changes.items():
        value = (value or "").strip()
        if len(value) > MAX_LEN:
            raise ValueError(f"{key} is longer than {MAX_LEN} characters")
        if not value or value == DEFAULTS[key]:
            conn.execute("DELETE FROM org_settings WHERE key = %s", (key,))
        else:
            conn.execute("INSERT INTO org_settings(key, value) VALUES (%s, %s) "
                         "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value", (key, value))
    return load(conn)
