"""
social_leads/models.py
All database queries for the Social Leads module.
Tables are prefixed: social_leads_*
Uses shared db/database.py helpers.
"""
from db.database import query, execute


# ─────────────────────────────────────────────────────────────────────────────
# Serialization helpers
# db.query() returns sqlite3.Row objects. Jinja templates can read them fine
# via dot/bracket access, BUT they are NOT JSON-serializable — any function
# whose result is passed to `| tojson` in a template must return plain dicts.
# We apply _rows() / _row() on every function so the return type is always
# predictable regardless of how the caller uses the data.
# ─────────────────────────────────────────────────────────────────────────────

def _rows(result) -> list:
    """Convert a list of sqlite3.Row objects to plain dicts."""
    if not result:
        return []
    return [dict(r) for r in result]


def _row(result):
    """Convert a single sqlite3.Row to a plain dict, or return None."""
    return dict(result) if result else None


# ─────────────────────────────────────────────────────────────────────────────
# LEAD CRUD
# ─────────────────────────────────────────────────────────────────────────────

def get_leads_for_user(user_id: int, status="", source="", search="") -> list:
    """Return leads assigned to a specific user."""
    sql = (
        "SELECT l.*, "
        "  u.username AS creator_name, "
        "  a.username AS assignee_name "
        "FROM social_leads_leads l "
        "LEFT JOIN users u ON u.id = l.created_by "
        "LEFT JOIN users a ON a.id = l.assigned_to "
        "WHERE l.assigned_to = ? "
    )
    params = [user_id]

    if status:
        sql += "AND l.status = ? "
        params.append(status)
    if source:
        sql += "AND l.source = ? "
        params.append(source)
    if search:
        sql += "AND (l.mobile LIKE ? OR l.description LIKE ?) "
        params += [f"%{search}%", f"%{search}%"]

    sql += "ORDER BY l.created_at DESC"
    return _rows(query(sql, tuple(params)))


def get_all_leads(status="", source="", search="", assigned_to=None) -> list:
    """Return all leads (admin view)."""
    sql = (
        "SELECT l.*, "
        "  u.username AS creator_name, "
        "  a.username AS assignee_name "
        "FROM social_leads_leads l "
        "LEFT JOIN users u ON u.id = l.created_by "
        "LEFT JOIN users a ON a.id = l.assigned_to "
        "WHERE 1=1 "
    )
    params = []

    if status:
        sql += "AND l.status = ? "
        params.append(status)
    if source:
        sql += "AND l.source = ? "
        params.append(source)
    if search:
        sql += "AND (l.mobile LIKE ? OR l.description LIKE ?) "
        params += [f"%{search}%", f"%{search}%"]
    if assigned_to:
        sql += "AND l.assigned_to = ? "
        params.append(assigned_to)

    sql += "ORDER BY l.created_at DESC"
    return _rows(query(sql, tuple(params)))


def get_lead_by_id(lead_id: int):
    return _row(query(
        "SELECT l.*, "
        "  u.username AS creator_name, "
        "  a.username AS assignee_name "
        "FROM social_leads_leads l "
        "LEFT JOIN users u ON u.id = l.created_by "
        "LEFT JOIN users a ON a.id = l.assigned_to "
        "WHERE l.id = ?",
        (lead_id,), one=True
    ))


def create_lead(
    mobile: str, source: str, description: str, notes: str,
    status: str, follow_up_date, created_by: int, assigned_to: int
) -> int:
    return execute(
        "INSERT INTO social_leads_leads "
        "(mobile, source, description, notes, status, follow_up_date, created_by, assigned_to) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (mobile, source, description, notes, status, follow_up_date, created_by, assigned_to)
    )


def update_lead(
    lead_id: int, mobile: str, source: str, description: str,
    notes: str, status: str, follow_up_date, assigned_to: int, updated_by: int
):
    execute(
        "UPDATE social_leads_leads SET "
        "mobile=?, source=?, description=?, notes=?, status=?, "
        "follow_up_date=?, assigned_to=?, updated_by=?, updated_at=datetime('now') "
        "WHERE id=?",
        (mobile, source, description, notes, status, follow_up_date,
         assigned_to, updated_by, lead_id)
    )


def delete_lead(lead_id: int):
    execute("DELETE FROM social_leads_notes WHERE lead_id=?", (lead_id,))
    execute("DELETE FROM social_leads_leads WHERE id=?", (lead_id,))


# ─────────────────────────────────────────────────────────────────────────────
# NOTES
# ─────────────────────────────────────────────────────────────────────────────

def get_notes(lead_id: int) -> list:
    return _rows(query(
        "SELECT n.*, u.username AS author "
        "FROM social_leads_notes n "
        "LEFT JOIN users u ON u.id = n.user_id "
        "WHERE n.lead_id=? ORDER BY n.created_at ASC",
        (lead_id,)
    ))


def add_note(lead_id: int, user_id: int, text: str) -> int:
    return execute(
        "INSERT INTO social_leads_notes (lead_id, user_id, text) VALUES (?, ?, ?)",
        (lead_id, user_id, text)
    )


# ─────────────────────────────────────────────────────────────────────────────
# TEAM MANAGEMENT
# ─────────────────────────────────────────────────────────────────────────────

def get_team_members() -> list:
    return _rows(query(
        "SELECT u.id, u.username, u.email "
        "FROM social_leads_team t "
        "JOIN users u ON u.id = t.user_id "
        "ORDER BY u.username"
    ))


def get_all_sales_users() -> list:
    """Users NOT already in the team."""
    return _rows(query(
        "SELECT u.id, u.username, u.email "
        "FROM users u "
        "WHERE u.id NOT IN (SELECT user_id FROM social_leads_team) "
        "ORDER BY u.username"
    ))


def add_team_member(user_id: int):
    execute(
        "INSERT OR IGNORE INTO social_leads_team (user_id) VALUES (?)",
        (user_id,)
    )


def remove_team_member(user_id: int):
    execute("DELETE FROM social_leads_team WHERE user_id=?", (user_id,))


# ─────────────────────────────────────────────────────────────────────────────
# ANALYTICS / CHARTS
# ─────────────────────────────────────────────────────────────────────────────

def get_dashboard_stats(user_id=None) -> dict:
    """Summary KPI counts per status. If user_id given, filter to that user."""
    where = "WHERE assigned_to = ?" if user_id else ""
    params = (user_id,) if user_id else ()

    rows = _rows(query(
        f"SELECT status, COUNT(*) as cnt FROM social_leads_leads {where} GROUP BY status",
        params
    ))
    total = _row(query(
        f"SELECT COUNT(*) as cnt FROM social_leads_leads {where}", params, one=True
    ))

    stats = {r["status"]: r["cnt"] for r in rows}
    stats["total"] = total["cnt"] if total else 0
    return stats


def get_leads_by_source(user_id=None) -> list:
    """Count of leads grouped by source (for pie/bar chart). Returns plain dicts."""
    where = "WHERE assigned_to = ?" if user_id else ""
    params = (user_id,) if user_id else ()
    return _rows(query(
        f"SELECT source, COUNT(*) as cnt FROM social_leads_leads {where} "
        f"GROUP BY source ORDER BY cnt DESC",
        params
    ))


def get_leads_by_status_over_time(user_id=None) -> list:
    """Leads per day for last 30 days, grouped by status. Returns plain dicts."""
    where = "AND assigned_to = ?" if user_id else ""
    params = (user_id,) if user_id else ()
    return _rows(query(
        f"SELECT DATE(created_at) as day, status, COUNT(*) as cnt "
        f"FROM social_leads_leads "
        f"WHERE created_at >= DATE('now', '-30 days') {where} "
        f"GROUP BY day, status ORDER BY day ASC",
        params
    ))


def get_conversion_by_exec() -> list:
    """Per-exec: total leads, converted count, conversion rate. Returns plain dicts."""
    return _rows(query(
        "SELECT a.username AS exec_name, "
        "  COUNT(l.id) AS total, "
        "  SUM(CASE WHEN l.status='converted' THEN 1 ELSE 0 END) AS converted, "
        "  ROUND(100.0 * SUM(CASE WHEN l.status='converted' THEN 1 ELSE 0 END) / MAX(COUNT(l.id), 1), 1) AS rate "
        "FROM social_leads_team t "
        "JOIN users a ON a.id = t.user_id "
        "LEFT JOIN social_leads_leads l ON l.assigned_to = t.user_id "
        "GROUP BY t.user_id ORDER BY converted DESC"
    ))


def get_exec_summary() -> list:
    """Per-exec breakdown across all statuses. Returns plain dicts."""
    return _rows(query(
        "SELECT a.username AS exec_name, l.status, COUNT(*) AS cnt "
        "FROM social_leads_leads l "
        "JOIN users a ON a.id = l.assigned_to "
        "WHERE l.assigned_to IN (SELECT user_id FROM social_leads_team) "
        "GROUP BY l.assigned_to, l.status ORDER BY a.username"
    ))


def get_follow_up_due(user_id=None) -> list:
    """Leads whose follow_up_date is today or overdue. Returns plain dicts."""
    where = "AND l.assigned_to = ?" if user_id else ""
    params = (user_id,) if user_id else ()
    return _rows(query(
        f"SELECT l.*, a.username AS assignee_name "
        f"FROM social_leads_leads l "
        f"LEFT JOIN users a ON a.id = l.assigned_to "
        f"WHERE l.follow_up_date IS NOT NULL "
        f"  AND l.follow_up_date <= DATE('now') "
        f"  AND l.status NOT IN ('converted','lost') {where} "
        f"ORDER BY l.follow_up_date ASC",
        params
    ))


def get_recent_activity(limit=20) -> list:
    """Latest updated/created leads for the activity feed. Returns plain dicts."""
    return _rows(query(
        "SELECT l.id, l.mobile, l.status, l.source, "
        "  a.username AS assignee_name, "
        "  COALESCE(l.updated_at, l.created_at) AS activity_at "
        "FROM social_leads_leads l "
        "LEFT JOIN users a ON a.id = l.assigned_to "
        "ORDER BY activity_at DESC LIMIT ?",
        (limit,)
    ))
