"""
core/decorators.py — Route-level permission decorators
"""
from functools import wraps
from flask import redirect, url_for, flash, abort
from core.auth import current_user, has_permission, can_access_module


def login_required(f):
    """Redirect to login if not authenticated."""
    @wraps(f)
    def decorated(*args, **kwargs):
        if not current_user():
            flash("Please log in to access this page.", "warning")
            return redirect(url_for("auth.login"))
        return f(*args, **kwargs)
    return decorated


def require_permission(module_slug: str, action: str = "view"):
    """
    Decorator factory. Usage:
        @require_permission("reports", "create")
        def my_route(): ...
    """
    def decorator(f):
        @wraps(f)
        def decorated(*args, **kwargs):
            user = current_user()
            if not user:
                flash("Please log in.", "warning")
                return redirect(url_for("auth.login"))
            if not has_permission(module_slug, action):
                flash(f"You don't have '{action}' access to this module.", "danger")
                abort(403)
            return f(*args, **kwargs)
        return decorated
    return decorator


def admin_required(f):
    """Restrict to admin or super_admin roles only."""
    @wraps(f)
    def decorated(*args, **kwargs):
        user = current_user()
        if not user:
            flash("Please log in.", "warning")
            return redirect(url_for("auth.login"))
        if user["role_name"] not in ("admin", "super_admin"):
            flash("Administrator access required.", "danger")
            abort(403)
        return f(*args, **kwargs)
    return decorated


def super_admin_required(f):
    """Restrict to super_admin only."""
    @wraps(f)
    def decorated(*args, **kwargs):
        user = current_user()
        if not user:
            flash("Please log in.", "warning")
            return redirect(url_for("auth.login"))
        if user["role_name"] != "super_admin":
            flash("Super administrator access required.", "danger")
            abort(403)
        return f(*args, **kwargs)
    return decorated
