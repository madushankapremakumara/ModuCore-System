"""
routes/auth_routes.py — Login, logout, forced password change
"""
from flask import Blueprint, render_template, request, redirect, url_for, flash, session, g
from core.auth import attempt_login, login_user, logout_user, current_user
from core.user_manager import change_own_password
from core.decorators import login_required

auth_bp = Blueprint("auth", __name__)


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user():
        return redirect(url_for("dashboard.index"))

    error = None
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        ip       = request.remote_addr

        user, err = attempt_login(username, password, ip)
        if err:
            error = err
        else:
            login_user(user)
            if user["must_change_pw"]:
                flash("Please set a new password before continuing.", "warning")
                return redirect(url_for("auth.change_password"))
            flash(f"Welcome back, {user['username']}!", "success")
            next_url = request.args.get("next") or url_for("dashboard.index")
            return redirect(next_url)

    return render_template("auth/login.html", error=error)


@auth_bp.route("/logout")
def logout():
    logout_user()
    flash("You have been logged out.", "info")
    return redirect(url_for("auth.login"))


@auth_bp.route("/change-password", methods=["GET", "POST"])
@login_required
def change_password():
    error = None
    if request.method == "POST":
        old_pw  = request.form.get("old_password", "")
        new_pw  = request.form.get("new_password", "")
        confirm = request.form.get("confirm_password", "")

        if new_pw != confirm:
            error = "New passwords do not match."
        elif len(new_pw) < 8:
            error = "Password must be at least 8 characters."
        else:
            ok, err = change_own_password(g.user["id"], old_pw, new_pw)
            if ok:
                flash("Password changed successfully.", "success")
                return redirect(url_for("dashboard.index"))
            else:
                error = err

    return render_template("auth/change_password.html", error=error)
