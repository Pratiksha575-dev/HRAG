"""The organisation profile: every name and title the user interface shows comes from here (or from the unit,
department and user records), so any organisation can rename things without changing code."""
from __future__ import annotations

from typing import Dict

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
