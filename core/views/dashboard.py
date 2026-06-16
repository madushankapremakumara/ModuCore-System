"""
core/views/dashboard.py — Main dashboard.
Replaces routes/dashboard_routes.py.
"""
from django.shortcuts import render
from core.decorators import login_required
from core.module_registry import get_enabled_modules_for_user
from core.models import AuditLog


@login_required
def index(request):
    user    = request.user
    modules = get_enabled_modules_for_user(user.role_id) if user.role_id else []

    recent_activity = (
        AuditLog.objects
        .filter(user=user)
        .order_by("-timestamp")[:5]
    )

    return render(request, "dashboard/index.html", {
        "modules":         modules,
        "recent_activity": recent_activity,
    })
