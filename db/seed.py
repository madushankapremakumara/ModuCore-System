"""
db/seed.py — Default data: roles, super_admin, sample modules
"""
import bcrypt
import sqlite3


def seed(conn: sqlite3.Connection):
    # ── Roles ──────────────────────────────────────────────
    roles = [
        ("super_admin", "Full system access. Cannot be modified.", 1),
        ("admin",       "Manage users, roles, and modules.",       1),
        ("viewer",      "Read-only access to assigned modules.",   0),
    ]
    conn.executemany(
        "INSERT INTO roles (name, description, is_system) VALUES (?,?,?)",
        roles
    )

    # ── Super admin user ────────────────────────────────────
    pw = bcrypt.hashpw(b"Admin@1234", bcrypt.gensalt()).decode()
    conn.execute(
        """INSERT INTO users (username, email, password_hash, role_id, must_change_pw)
           VALUES ('superadmin', 'superadmin@system.local', ?, 1, 1)""",
        (pw,)
    )

    # ── Modules ─────────────────────────────────────────────
    modules = [
        ("reports",          "Reports",           "Reporting and analytics",     "1.0.0", "bar-chart-2",  1, 10),
        ("sample_inventory", "Inventory",         "Stock and inventory tracking","1.0.0", "package",      1, 20),
    ]
    conn.executemany(
        "INSERT INTO modules (slug, name, description, version, icon, is_enabled, sort_order) VALUES (?,?,?,?,?,?,?)",
        modules
    )

    # ── Give super_admin all permissions on all modules ─────
    # role_id=1 = super_admin
    actions = ["view", "create", "edit", "delete", "admin"]
    perms = []
    cur = conn.execute("SELECT id FROM modules")
    for mod in cur.fetchall():
        for action in actions:
            perms.append((1, mod["id"], action))
    conn.executemany(
        "INSERT OR IGNORE INTO role_permissions (role_id, module_id, action) VALUES (?,?,?)",
        perms
    )

    # ── Give admin view+create+edit+delete on all modules ───
    # role_id=2 = admin
    admin_perms = []
    cur2 = conn.execute("SELECT id FROM modules")
    for mod in cur2.fetchall():
        for action in ["view", "create", "edit", "delete"]:
            admin_perms.append((2, mod["id"], action))
    conn.executemany(
        "INSERT OR IGNORE INTO role_permissions (role_id, module_id, action) VALUES (?,?,?)",
        admin_perms
    )

    # ── Give viewer 'view' only on all modules ───────────────
    # role_id=3 = viewer
    view_perms = []
    cur3 = conn.execute("SELECT id FROM modules")
    for mod in cur3.fetchall():
        view_perms.append((3, mod["id"], "view"))
    conn.executemany(
        "INSERT OR IGNORE INTO role_permissions (role_id, module_id, action) VALUES (?,?,?)",
        view_perms
    )

    conn.commit()
    print("[seed] Default roles, superadmin user, and modules created.")
    print("[seed] Login: superadmin / Admin@1234  (you will be prompted to change it)")
