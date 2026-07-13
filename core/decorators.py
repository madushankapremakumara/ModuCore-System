"""
core/decorators.py — Permission decorators.
Direct Django equivalents of the Flask decorators.

NOTE: These decorators should NOT send notifications for routine access control.
Notifications should only be sent for important business events, not for every
permission check or login requirement.
"""
from functools import wraps
from django.shortcuts import redirect
from django.http import HttpResponseForbidden
from django.shortcuts import render


def login_required(view_func):
    """Redirect to login if not authenticated. No notification - this is routine."""
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect(f"/auth/login/?next={request.path}")
        return view_func(request, *args, **kwargs)
    return wrapper


def require_permission(module_slug: str, action: str = "view"):
    """
    Decorator factory.  Usage:
        @require_permission("reports", "create")
        def my_view(request): ...
    
    NOTE: No notification on permission denied - this would spam users.
    """
    def decorator(view_func):
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect(f"/auth/login/?next={request.path}")

            # super_admin bypasses all checks
            if request.user.role_name == "super_admin":
                return view_func(request, *args, **kwargs)

            perms = getattr(request, "moducore_permissions", {})
            if action not in perms.get(module_slug, set()):
                return render(request, "errors/403.html", status=403)
            return view_func(request, *args, **kwargs)
        return wrapper
    return decorator


def admin_required(view_func):
    """Restrict to admin or super_admin roles. No notification - routine access control."""
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect(f"/auth/login/?next={request.path}")
        if request.user.role_name not in ("admin", "super_admin"):
            return render(request, "errors/403.html", status=403)
        return view_func(request, *args, **kwargs)
    return wrapper


def super_admin_required(view_func):
    """Restrict to super_admin only. No notification - routine access control."""
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect(f"/auth/login/?next={request.path}")
        if request.user.role_name != "super_admin":
            return render(request, "errors/403.html", status=403)
        return view_func(request, *args, **kwargs)
    return wrapper
