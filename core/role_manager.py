"""
core/role_manager.py — CRUD for roles and action-level permissions
"""
from db.database import query, execute, execute_many
from core.audit import log_action

ALL_ACTIONS = ["view", "create", "edit", "delete", "admin"]


def get_all_roles():
    return query(
        "SELECT r.*, COUNT(u.id) AS user_count "
        "FROM roles r LEFT JOIN users u ON u.role_id = r.id "
        "GROUP BY r.id ORDER BY r.is_system DESC, r.name"
    )


def get_role_by_id(role_id: int):
    return query("SELECT * FROM roles WHERE id=?", (role_id,), one=True)


def get_role_permissions(role_id: int) -> dict:
    """
    Returns {module_slug: set(actions)} for the given role.
    """
    rows = query(
        "SELECT m.slug, m.name, m.icon, rp.action "
        "FROM modules m "
        "LEFT JOIN role_permissions rp ON rp.module_id = m.id AND rp.role_id = ? "
        "WHERE m.is_enabled = 1 "
        "ORDER BY m.sort_order",
        (role_id,)
    )
    result = {}
    for row in rows:
        slug = row["slug"]
        if slug not in result:
            result[slug] = {
                "name": row["name"],
                "icon": row["icon"],
                "actions": set()
            }
        if row["action"]:
            result[slug]["actions"].add(row["action"])
    return result


def get_all_modules_with_permissions(role_id: int) -> list:
    """Return all enabled modules with permission flags for a role."""
    mods = query("SELECT * FROM modules WHERE is_enabled=1 ORDER BY sort_order")
    perms = get_role_permissions(role_id)
    result = []
    for mod in mods:
        actions = perms.get(mod["slug"], {}).get("actions", set())
        result.append({
            **dict(mod),
            "actions": actions,
        })
    return result


def create_role(name: str, description: str, actor_id: int) -> tuple:
    """Returns (role_id, error)."""
    existing = query("SELECT id FROM roles WHERE name=?", (name,), one=True)
    if existing:
        return None, f"Role '{name}' already exists."
    role_id = execute(
        "INSERT INTO roles (name, description, is_system, created_by) VALUES (?,?,0,?)",
        (name, description, actor_id)
    )
    log_action(user_id=actor_id, username=None,
               action="role.create", target=f"role:{role_id}",
               detail=f"Created role '{name}'")
    return role_id, None


def update_role(role_id: int, description: str, actor_id: int) -> tuple:
    role = get_role_by_id(role_id)
    if not role:
        return False, "Role not found."
    if role["is_system"]:
        return False, "System roles cannot be modified."
    execute("UPDATE roles SET description=? WHERE id=?", (description, role_id))
    log_action(user_id=actor_id, username=None,
               action="role.edit", target=f"role:{role_id}")
    return True, None


def delete_role(role_id: int, actor_id: int) -> tuple:
    role = get_role_by_id(role_id)
    if not role:
        return False, "Role not found."
    if role["is_system"]:
        return False, "System roles cannot be deleted."
    in_use = query("SELECT COUNT(*) AS cnt FROM users WHERE role_id=?", (role_id,), one=True)
    if in_use["cnt"] > 0:
        return False, f"Cannot delete: {in_use['cnt']} user(s) are assigned this role."
    execute("DELETE FROM roles WHERE id=?", (role_id,))
    log_action(user_id=actor_id, username=None,
               action="role.delete", target=f"role:{role_id}",
               detail=f"Deleted role '{role['name']}'")
    return True, None


def update_permissions(role_id: int, module_actions: dict, actor_id: int):
    """
    Replace all permissions for a role.
    module_actions = {module_id: [action, ...], ...}
    """
    role = get_role_by_id(role_id)
    if not role:
        return False, "Role not found."
    if role["name"] == "super_admin":
        return False, "Super admin permissions cannot be modified."

    # Delete existing
    execute("DELETE FROM role_permissions WHERE role_id=?", (role_id,))

    # Insert new
    rows = []
    for module_id, actions in module_actions.items():
        for action in actions:
            if action in ALL_ACTIONS:
                rows.append((role_id, int(module_id), action))

    if rows:
        execute_many(
            "INSERT OR IGNORE INTO role_permissions (role_id, module_id, action) VALUES (?,?,?)",
            rows
        )

    log_action(user_id=actor_id, username=None,
               action="permission.update", target=f"role:{role_id}",
               detail=f"Updated permissions for {len(module_actions)} modules")
    return True, None
