"""
routes/dashboard_routes.py — Main dashboard
"""
from flask import Blueprint, render_template, g
from core.decorators import login_required
from core.module_loader import get_enabled_modules_for_user
from db.database import query

dashboard_bp = Blueprint("dashboard", __name__)


@dashboard_bp.route("/")
@login_required
def index():
    user = g.user
    modules = get_enabled_modules_for_user(user["role_id"]) if user["role_id"] else []

    # Recent audit entries for this user
    recent_activity = query(
        "SELECT action, target, detail, timestamp FROM audit_log "
        "WHERE user_id=? ORDER BY timestamp DESC LIMIT 5",
        (user["id"],)
    )
    return render_template("dashboard/index.html",
                           modules=modules,
                           recent_activity=recent_activity)
