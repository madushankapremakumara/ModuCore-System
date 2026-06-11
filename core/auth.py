"""
core/auth.py — Authentication: login, logout, JWT, bcrypt, current user
"""
import bcrypt
import jwt
import datetime
from functools import wraps
from flask import request, session, redirect, url_for, flash, g
from db.database import query, execute
from core.audit import log_action
from config import Config


# ── Password helpers ────────────────────────────────────────────────────────

def hash_password(plain: str) -> str:
    return bcrypt.hashpw(plain.encode(), bcrypt.gensalt()).decode()


def check_password(plain: str, hashed: str) -> bool:
    return bcrypt.checkpw(plain.encode(), hashed.encode())


# ── JWT helpers ─────────────────────────────────────────────────────────────

def create_token(user_id: int) -> str:
    payload = {
        "sub": user_id,
        "iat": datetime.datetime.utcnow(),
        "exp": datetime.datetime.utcnow() + datetime.timedelta(hours=Config.JWT_EXPIRY_HOURS),
    }
    return jwt.encode(payload, Config.SECRET_KEY, algorithm="HS256")


def decode_token(token: str) -> dict | None:
    try:
        return jwt.decode(token, Config.SECRET_KEY, algorithms=["HS256"])
    except jwt.ExpiredSignatureError:
        return None
    except jwt.InvalidTokenError:
        return None


# ── Login / Logout ───────────────────────────────────────────────────────────

def attempt_login(username: str, password: str, ip: str = None):
    """
    Validate credentials. Returns (user_row, error_string).
    On success: user_row is the DB row, error is None.
    On failure: user_row is None, error is a message string.
    """
    user = query(
        "SELECT u.*, r.name AS role_name FROM users u "
        "LEFT JOIN roles r ON r.id = u.role_id "
        "WHERE u.username = ?",
        (username,), one=True
    )

    if not user:
        return None, "Invalid username or password."

    if not user["is_active"]:
        return None, "Your account has been deactivated. Contact an administrator."

    if not check_password(password, user["password_hash"]):
        log_action(user_id=user["id"], username=username,
                   action="auth.login_fail", target=f"user:{user['id']}",
                   detail="Bad password", ip=ip)
        return None, "Invalid username or password."

    # Update last_login
    execute("UPDATE users SET last_login = datetime('now') WHERE id = ?", (user["id"],))
    log_action(user_id=user["id"], username=username,
               action="auth.login", target=f"user:{user['id']}",
               detail="Login successful", ip=ip)

    return user, None


def login_user(user_row, response=None):
    """Store user id in Flask session."""
    session.clear()
    session["user_id"]   = user_row["id"]
    session["username"]  = user_row["username"]
    session["role_name"] = user_row["role_name"]


def logout_user():
    user_id  = session.get("user_id")
    username = session.get("username")
    session.clear()
    if user_id:
        log_action(user_id=user_id, username=username,
                   action="auth.logout", target=f"user:{user_id}")


# ── Current user loader ──────────────────────────────────────────────────────

def load_current_user():
    """
    Populates g.user (full row + permissions dict) from session.
    Call this in a before_request hook.
    """
    g.user = None
    user_id = session.get("user_id")
    if not user_id:
        return

    user = query(
        "SELECT u.*, r.name AS role_name, r.is_system AS role_is_system "
        "FROM users u LEFT JOIN roles r ON r.id = u.role_id "
        "WHERE u.id = ? AND u.is_active = 1",
        (user_id,), one=True
    )
    if not user:
        session.clear()
        return

    # Build permission set: {module_slug: {action, ...}}
    perms_raw = query(
        "SELECT m.slug, rp.action "
        "FROM role_permissions rp "
        "JOIN modules m ON m.id = rp.module_id "
        "WHERE rp.role_id = ? AND m.is_enabled = 1",
        (user["role_id"],)
    )
    permissions = {}
    for row in perms_raw:
        permissions.setdefault(row["slug"], set()).add(row["action"])

    g.user        = dict(user)
    g.permissions = permissions


def current_user():
    return getattr(g, "user", None)


def has_permission(module_slug: str, action: str) -> bool:
    """Check if the current user has a specific action on a module."""
    user = current_user()
    if not user:
        return False
    if user["role_name"] == "super_admin":
        return True
    perms = getattr(g, "permissions", {})
    return action in perms.get(module_slug, set())


def can_access_module(module_slug: str) -> bool:
    return has_permission(module_slug, "view")
