"""
core/decorators.py — Permission decorators.
Direct Django equivalents of the Flask decorators.
"""
from functools import wraps
from django.shortcuts import redirect
from django.http import HttpResponseForbidden
from django.shortcuts import render


def login_required(view_func):
    """Redirect to login if not authenticated."""
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            from core.notifications import notify_user
            notify_user(
                request.user,
                "Please log in to access this page.",
                module="core",
                verb="auth.login_required",
                level="warning",
            )
            return redirect(f"/auth/login/?next={request.path}")
        return view_func(request, *args, **kwargs)
    return wrapper


def require_permission(module_slug: str, action: str = "view"):
    """
    Decorator factory.  Usage:
        @require_permission("reports", "create")
        def my_view(request): ...
    """
    def decorator(view_func):
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            if not request.user.is_authenticated:
                from core.notifications import notify_user
                notify_user(
                    request.user,
                    "Please log in.",
                    module="core",
                    verb="auth.login_required",
                    level="warning",
                )
                return redirect(f"/auth/login/?next={request.path}")

            # super_admin bypasses all checks
            if request.user.role_name == "super_admin":
                return view_func(request, *args, **kwargs)

            perms = getattr(request, "moducore_permissions", {})
            if action not in perms.get(module_slug, set()):
                from core.notifications import notify_user
                notify_user(
                    request.user,
                    f"You don't have '{action}' access to this module.",
                    module="core",
                    verb="permission.denied",
                    level="danger",
                )
                return render(request, "errors/403.html", status=403)
            return view_func(request, *args, **kwargs)
        return wrapper
    return decorator


def admin_required(view_func):
    """Restrict to admin or super_admin roles."""
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            from core.notifications import notify_user
            notify_user(
                request.user,
                "Please log in.",
                module="core",
                verb="auth.login_required",
                level="warning",
            )
            return redirect(f"/auth/login/?next={request.path}")
        if request.user.role_name not in ("admin", "super_admin"):
            from core.notifications import notify_user
            notify_user(
                request.user,
                "Administrator access required.",
                module="core",
                verb="permission.admin_required",
                level="danger",
            )
            return render(request, "errors/403.html", status=403)
        return view_func(request, *args, **kwargs)
    return wrapper


def super_admin_required(view_func):
    """Restrict to super_admin only."""
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            from core.notifications import notify_user
            notify_user(
                request.user,
                "Please log in.",
                module="core",
                verb="auth.login_required",
                level="warning",
            )
            return redirect(f"/auth/login/?next={request.path}")
        if request.user.role_name != "super_admin":
            from core.notifications import notify_user
            notify_user(
                request.user,
                "Super administrator access required.",
                module="core",
                verb="permission.super_admin_required",
                level="danger",
            )
            return render(request, "errors/403.html", status=403)
        return view_func(request, *args, **kwargs)
    return wrapper
