"""
core/views/auth.py — Login, logout, forced password change.
Replaces routes/auth_routes.py.
"""
from django.shortcuts import render, redirect
from django.contrib.auth import authenticate, login, logout
from django.utils import timezone
from core.decorators import login_required
from core.audit import log_action
from core.notifications import notify_user


def login_view(request):
    if request.user.is_authenticated:
        return redirect("/")

    error = None
    if request.method == "POST":
        username = request.POST.get("username", "").strip()
        password = request.POST.get("password", "")
        ip       = getattr(request, "client_ip", request.META.get("REMOTE_ADDR"))

        user = authenticate(request, username=username, password=password)
        if user is None:
            # Log failed attempt if user exists
            from core.models import User
            try:
                u = User.objects.get(username=username)
                log_action(u.id, username, "auth.login_fail",
                           target=f"user:{u.id}", detail="Bad password", ip=ip)
            except User.DoesNotExist:
                pass
            error = "Invalid username or password."
        elif not user.is_active:
            error = "Your account has been deactivated. Contact an administrator."
        else:
            login(request, user)
            user.last_login = timezone.now()
            user.save(update_fields=["last_login"])
            log_action(user.id, user.username, "auth.login",
                       target=f"user:{user.id}", detail="Login successful", ip=ip)

            if user.must_change_pw:
                notify_user(
                    user, "Please set a new password before continuing.",
                    module="core", verb="auth.password_change_required", level="warning",
                )
                return redirect("/auth/change-password/")

            notify_user(
                user, f"Welcome back, {user.username}!",
                module="core", verb="auth.login", level="success",
            )
            next_url = request.GET.get("next") or "/"
            return redirect(next_url)

    return render(request, "auth/login.html", {"error": error})


def logout_view(request):
    user_id  = request.user.id if request.user.is_authenticated else None
    username = request.user.username if request.user.is_authenticated else None
    user_obj = request.user if request.user.is_authenticated else None
    logout(request)
    if user_id:
        log_action(user_id, username, "auth.logout", target=f"user:{user_id}")
    notify_user(
        user_obj, "You have been logged out.",
        module="core", verb="auth.logout", level="info",
    )
    return redirect("/auth/login/")


@login_required
def change_password(request):
    error = None
    if request.method == "POST":
        old_pw  = request.POST.get("old_password", "")
        new_pw  = request.POST.get("new_password", "")
        confirm = request.POST.get("confirm_password", "")

        if new_pw != confirm:
            error = "New passwords do not match."
        elif len(new_pw) < 8:
            error = "Password must be at least 8 characters."
        else:
            user = request.user
            if not user.check_password(old_pw):
                error = "Current password is incorrect."
            else:
                user.set_password(new_pw)
                user.must_change_pw = False
                user.save(update_fields=["password", "must_change_pw"])
                # Re-login to refresh session after password change
                from django.contrib.auth import update_session_auth_hash
                update_session_auth_hash(request, user)
                log_action(user.id, user.username,
                           "user.change_password", target=f"user:{user.id}")
                notify_user(
                    user, "Password changed successfully.",
                    module="core", verb="user.change_password", level="success",
                )
                return redirect("/")

    return render(request, "auth/change_password.html", {"error": error})
