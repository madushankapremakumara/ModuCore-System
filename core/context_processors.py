"""
core/context_processors.py — Injects sidebar_modules, permissions, node_pending
into every template context. Replaces Flask's @app.context_processor.
"""
from core.module_registry import get_enabled_modules_for_user
from core.notifications import unread_count


def inject_globals(request):
    user = request.user if request.user.is_authenticated else None
    sidebar_modules = []

    if user and getattr(user, "role_id", None):
        try:
            sidebar_modules = get_enabled_modules_for_user(user.role_id)
        except Exception:
            pass

    return {
        "current_user":    user,
        "sidebar_modules": sidebar_modules,
        "permissions":     getattr(request, "moducore_permissions", {}),
        "node_pending":    getattr(request, "node_pending", False),
        "node_ip":         getattr(request, "client_ip", None),
        "unread_notifications_count": unread_count(user),
    }
