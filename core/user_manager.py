"""
core/user_manager.py — CRUD operations for users
"""
from db.database import query, execute
from core.auth import hash_password
from core.audit import log_action


def get_all_users(page=1, page_size=20):
    offset = (page - 1) * page_size
    users = query(
        "SELECT u.id, u.username, u.email, u.is_active, u.must_change_pw, "
        "       u.created_at, u.last_login, r.name AS role_name "
        "FROM users u LEFT JOIN roles r ON r.id = u.role_id "
        "ORDER BY u.created_at DESC LIMIT ? OFFSET ?",
        (page_size, offset)
    )
    total = query("SELECT COUNT(*) AS cnt FROM users", one=True)["cnt"]
    return users, total


def get_user_by_id(user_id: int):
    return query(
        "SELECT u.*, r.name AS role_name FROM users u "
        "LEFT JOIN roles r ON r.id = u.role_id WHERE u.id = ?",
        (user_id,), one=True
    )


def create_user(username: str, email: str, password: str,
                role_id: int, created_by: int, must_change_pw=True) -> tuple:
    """Returns (new_user_id, error_string)."""
    existing = query(
        "SELECT id FROM users WHERE username=? OR email=?",
        (username, email), one=True
    )
    if existing:
        return None, "Username or email already exists."

    pw_hash = hash_password(password)
    uid = execute(
        "INSERT INTO users (username, email, password_hash, role_id, created_by, must_change_pw) "
        "VALUES (?,?,?,?,?,?)",
        (username, email, pw_hash, role_id, created_by, int(must_change_pw))
    )
    log_action(user_id=created_by, username=None,
               action="user.create", target=f"user:{uid}",
               detail=f"Created user '{username}' with role_id={role_id}")
    return uid, None


def update_user(user_id: int, email: str, role_id: int,
                is_active: bool, actor_id: int) -> tuple:
    """Returns (True, None) or (False, error_string)."""
    existing = query(
        "SELECT id FROM users WHERE email=? AND id != ?",
        (email, user_id), one=True
    )
    if existing:
        return False, "Email already in use by another account."

    execute(
        "UPDATE users SET email=?, role_id=?, is_active=? WHERE id=?",
        (email, role_id, int(is_active), user_id)
    )
    log_action(user_id=actor_id, username=None,
               action="user.edit", target=f"user:{user_id}",
               detail=f"Updated email/role/active status")
    return True, None


def reset_password(user_id: int, new_password: str,
                   actor_id: int, force_change=True):
    pw_hash = hash_password(new_password)
    execute(
        "UPDATE users SET password_hash=?, must_change_pw=? WHERE id=?",
        (pw_hash, int(force_change), user_id)
    )
    log_action(user_id=actor_id, username=None,
               action="user.reset_password", target=f"user:{user_id}")


def change_own_password(user_id: int, old_password: str,
                        new_password: str) -> tuple:
    from core.auth import check_password
    user = query("SELECT password_hash FROM users WHERE id=?", (user_id,), one=True)
    if not user or not check_password(old_password, user["password_hash"]):
        return False, "Current password is incorrect."
    pw_hash = hash_password(new_password)
    execute(
        "UPDATE users SET password_hash=?, must_change_pw=0 WHERE id=?",
        (pw_hash, user_id)
    )
    log_action(user_id=user_id, username=None,
               action="user.change_password", target=f"user:{user_id}")
    return True, None


def deactivate_user(user_id: int, actor_id: int):
    execute("UPDATE users SET is_active=0 WHERE id=?", (user_id,))
    log_action(user_id=actor_id, username=None,
               action="user.deactivate", target=f"user:{user_id}")


def activate_user(user_id: int, actor_id: int):
    execute("UPDATE users SET is_active=1 WHERE id=?", (user_id,))
    log_action(user_id=actor_id, username=None,
               action="user.activate", target=f"user:{user_id}")
