"""
db/database.py — SQLite connection helpers
"""
import sqlite3
import os
from pathlib import Path

DB_PATH = os.environ.get("DB_PATH", str(Path(__file__).parent / "app.db"))
SCHEMA_PATH = Path(__file__).parent / "schema.sql"
SEED_PATH   = Path(__file__).parent / "seed.py"


def get_connection() -> sqlite3.Connection:
    """Return a connection with row_factory and FK support."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    """Create tables from schema and run seed if DB is empty."""
    conn = get_connection()
    with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
        conn.executescript(f.read())
    conn.commit()

    # Apply incremental schema changes
    migrate_schema(conn)

    # Only seed if no roles exist yet
    cur = conn.execute("SELECT COUNT(*) FROM roles")
    if cur.fetchone()[0] == 0:
        from db.seed import seed
        seed(conn)

    conn.close()


def query(sql: str, params=(), one=False):
    """Execute a SELECT and return Row(s)."""
    conn = get_connection()
    cur = conn.execute(sql, params)
    result = cur.fetchone() if one else cur.fetchall()
    conn.close()
    return result


def execute(sql: str, params=()) -> int:
    """Execute INSERT/UPDATE/DELETE, return lastrowid."""
    conn = get_connection()
    cur = conn.execute(sql, params)
    conn.commit()
    last_id = cur.lastrowid
    conn.close()
    return last_id


def execute_many(sql: str, param_list: list):
    conn = get_connection()
    conn.executemany(sql, param_list)
    conn.commit()
    conn.close()


def migrate_schema(conn):
    """Apply incremental schema changes safely."""
    cols = [r[1] for r in conn.execute("PRAGMA table_info(modules)").fetchall()]
    if "install_status" not in cols:
        conn.execute(
            "ALTER TABLE modules ADD COLUMN install_status TEXT NOT NULL DEFAULT 'ok'"
            " CHECK(install_status IN ('ok','install_failed','pending_restart'))"
        )
    if "installed_at" not in cols:
        conn.execute("ALTER TABLE modules ADD COLUMN installed_at TEXT")
    if "installed_by" not in cols:
        conn.execute("ALTER TABLE modules ADD COLUMN installed_by INTEGER REFERENCES users(id)")
    conn.commit()
