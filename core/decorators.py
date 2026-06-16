"""
core/decorators.py — Permission decorators.
Direct Django equivalents of the Flask decorators.
"""
from functools import wraps
from django.shortcuts import redirect
from django.contrib import messages
from django.http import HttpResponseForbidden
from django.shortcuts import render


def login_required(view_func):
    """Redirect to login if not authenticated."""
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            messages.warning(request, "Please log in to access this page.")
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
                messages.warning(request, "Please log in.")
                return redirect(f"/auth/login/?next={request.path}")

            # super_admin bypasses all checks
            if request.user.role_name == "super_admin":
                return view_func(request, *args, **kwargs)

            perms = getattr(request, "moducore_permissions", {})
            if action not in perms.get(module_slug, set()):
                messages.error(
                    request,
                    f"You don't have '{action}' access to this module."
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
            messages.warning(request, "Please log in.")
            return redirect(f"/auth/login/?next={request.path}")
        if request.user.role_name not in ("admin", "super_admin"):
            messages.error(request, "Administrator access required.")
            return render(request, "errors/403.html", status=403)
        return view_func(request, *args, **kwargs)
    return wrapper


def super_admin_required(view_func):
    """Restrict to super_admin only."""
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            messages.warning(request, "Please log in.")
            return redirect(f"/auth/login/?next={request.path}")
        if request.user.role_name != "super_admin":
            messages.error(request, "Super administrator access required.")
            return render(request, "errors/403.html", status=403)
        return view_func(request, *args, **kwargs)
    return wrapper
