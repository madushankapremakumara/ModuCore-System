"""
routes/admin_routes.py — User mgmt, Role mgmt, Module mgmt, Audit log
"""
from flask import Blueprint, render_template, request, redirect, url_for, flash, g, abort
from core.decorators import login_required, admin_required, super_admin_required
from core.user_manager import (get_all_users, get_user_by_id, create_user,
                                update_user, reset_password,
                                deactivate_user, activate_user)
from core.role_manager import (get_all_roles, get_role_by_id,
                                get_all_modules_with_permissions,
                                create_role, update_role, delete_role,
                                update_permissions)
from core.module_loader import get_all_modules, toggle_module
from db.database import query

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


# ── User Management ──────────────────────────────────────────────────────────

@admin_bp.route("/users")
@admin_required
def users():
    page  = int(request.args.get("page", 1))
    search = request.args.get("q", "").strip()
    if search:
        all_users = query(
            "SELECT u.*, r.name AS role_name FROM users u "
            "LEFT JOIN roles r ON r.id = u.role_id "
            "WHERE u.username LIKE ? OR u.email LIKE ? "
            "ORDER BY u.created_at DESC",
            (f"%{search}%", f"%{search}%")
        )
        total = len(all_users)
    else:
        all_users, total = get_all_users(page)
    roles = get_all_roles()
    return render_template("admin/users.html",
                           users=all_users, total=total,
                           page=page, roles=roles, search=search)


@admin_bp.route("/users/new", methods=["GET", "POST"])
@admin_required
def create_user_view():
    roles = get_all_roles()
    error = None
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email    = request.form.get("email", "").strip()
        password = request.form.get("password", "")
        role_id  = request.form.get("role_id")
        force_pw = request.form.get("must_change_pw") == "on"

        if not all([username, email, password, role_id]):
            error = "All fields are required."
        elif len(password) < 8:
            error = "Password must be at least 8 characters."
        else:
            uid, err = create_user(username, email, password,
                                   int(role_id), g.user["id"], force_pw)
            if err:
                error = err
            else:
                flash(f"User '{username}' created successfully.", "success")
                return redirect(url_for("admin.users"))

    return render_template("admin/user_form.html", roles=roles,
                           error=error, user=None, mode="create")


@admin_bp.route("/users/<int:user_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_user(user_id):
    target = get_user_by_id(user_id)
    if not target:
        abort(404)
    roles = get_all_roles()
    error = None

    # Prevent non-super-admin from editing super_admin
    if target["role_name"] == "super_admin" and g.user["role_name"] != "super_admin":
        flash("Only super admins can edit a super admin account.", "danger")
        return redirect(url_for("admin.users"))

    if request.method == "POST":
        email     = request.form.get("email", "").strip()
        role_id   = request.form.get("role_id")
        is_active = request.form.get("is_active") == "on"

        ok, err = update_user(user_id, email, int(role_id),
                              is_active, g.user["id"])
        if ok:
            flash("User updated.", "success")
            return redirect(url_for("admin.users"))
        error = err

    return render_template("admin/user_form.html", roles=roles,
                           error=error, user=target, mode="edit")


@admin_bp.route("/users/<int:user_id>/reset-password", methods=["POST"])
@admin_required
def do_reset_password(user_id):
    new_pw = request.form.get("new_password", "")
    if len(new_pw) < 8:
        flash("Password must be at least 8 characters.", "danger")
    else:
        reset_password(user_id, new_pw, g.user["id"], force_change=True)
        flash("Password reset. User must change it on next login.", "success")
    return redirect(url_for("admin.edit_user", user_id=user_id))


@admin_bp.route("/users/<int:user_id>/toggle-active", methods=["POST"])
@admin_required
def toggle_active(user_id):
    target = get_user_by_id(user_id)
    if not target:
        abort(404)
    if target["id"] == g.user["id"]:
        flash("You cannot deactivate your own account.", "danger")
    elif target["role_name"] == "super_admin" and g.user["role_name"] != "super_admin":
        flash("Only super admins can deactivate a super admin.", "danger")
    else:
        if target["is_active"]:
            deactivate_user(user_id, g.user["id"])
            flash(f"User '{target['username']}' deactivated.", "warning")
        else:
            activate_user(user_id, g.user["id"])
            flash(f"User '{target['username']}' activated.", "success")
    return redirect(url_for("admin.users"))


# ── Role Management ──────────────────────────────────────────────────────────

@admin_bp.route("/roles")
@admin_required
def roles():
    all_roles = get_all_roles()
    return render_template("admin/roles.html", roles=all_roles)


@admin_bp.route("/roles/new", methods=["GET", "POST"])
@admin_required
def create_role_view():
    error = None
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        desc = request.form.get("description", "").strip()
        if not name:
            error = "Role name is required."
        else:
            role_id, err = create_role(name, desc, g.user["id"])
            if err:
                error = err
            else:
                flash(f"Role '{name}' created.", "success")
                return redirect(url_for("admin.edit_role_permissions", role_id=role_id))
    return render_template("admin/role_form.html", error=error, role=None)


@admin_bp.route("/roles/<int:role_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_role(role_id):
    role = get_role_by_id(role_id)
    if not role:
        abort(404)
    error = None
    if request.method == "POST":
        desc = request.form.get("description", "").strip()
        ok, err = update_role(role_id, desc, g.user["id"])
        if ok:
            flash("Role updated.", "success")
            return redirect(url_for("admin.roles"))
        error = err
    return render_template("admin/role_form.html", error=error, role=role)


@admin_bp.route("/roles/<int:role_id>/permissions", methods=["GET", "POST"])
@admin_required
def edit_role_permissions(role_id):
    role = get_role_by_id(role_id)
    if not role:
        abort(404)

    if role["name"] == "super_admin":
        flash("Super admin permissions cannot be modified.", "info")
        return redirect(url_for("admin.roles"))

    modules_with_perms = get_all_modules_with_permissions(role_id)

    if request.method == "POST":
        # Parse form: module_{id}_{action} checkboxes
        module_actions = {}
        for key in request.form:
            if key.startswith("perm_"):
                parts = key.split("_")
                if len(parts) == 3:
                    _, mod_id, action = parts
                    module_actions.setdefault(mod_id, []).append(action)
        ok, err = update_permissions(role_id, module_actions, g.user["id"])
        if ok:
            flash("Permissions updated.", "success")
            return redirect(url_for("admin.roles"))
        flash(err, "danger")

    return render_template("admin/role_permissions.html",
                           role=role, modules=modules_with_perms)


@admin_bp.route("/roles/<int:role_id>/delete", methods=["POST"])
@admin_required
def delete_role_view(role_id):
    ok, err = delete_role(role_id, g.user["id"])
    if ok:
        flash("Role deleted.", "success")
    else:
        flash(err, "danger")
    return redirect(url_for("admin.roles"))


# ── Module Management ────────────────────────────────────────────────────────

@admin_bp.route("/modules")
@super_admin_required
def modules_view():
    all_mods = get_all_modules()
    return render_template("admin/modules.html", modules=all_mods)


@admin_bp.route("/modules/<int:module_id>/toggle", methods=["POST"])
@super_admin_required
def toggle_module_view(module_id):
    enabled = request.form.get("enabled") == "1"
    toggle_module(module_id, enabled, g.user["id"])
    state = "enabled" if enabled else "disabled"
    flash(f"Module {state}.", "success")
    return redirect(url_for("admin.modules_view"))


# ── Audit Log ────────────────────────────────────────────────────────────────

@admin_bp.route("/audit")
@admin_required
def audit_log():
    page    = int(request.args.get("page", 1))
    limit   = 50
    offset  = (page - 1) * limit
    entries = query(
        "SELECT al.*, u.username AS actor "
        "FROM audit_log al LEFT JOIN users u ON u.id = al.user_id "
        "ORDER BY al.timestamp DESC LIMIT ? OFFSET ?",
        (limit, offset)
    )
    total = query("SELECT COUNT(*) AS cnt FROM audit_log", one=True)["cnt"]
    return render_template("admin/audit_log.html",
                           entries=entries, total=total,
                           page=page, limit=limit)
