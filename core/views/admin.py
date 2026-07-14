"""
core/views/admin.py — User mgmt, Role mgmt, Module mgmt, Audit log.
Replaces routes/admin_routes.py.
"""
from django.shortcuts import render, redirect, get_object_or_404
from django.db.models import Count, Q
from django.conf import settings

from core.decorators import login_required, admin_required, super_admin_required
from core.models import User, Role, Module, RolePermission, AuditLog
from core.audit import log_action
from core.notifications import notify_user, notify_admins, notify_role

ALL_ACTIONS = ["view", "create", "edit", "delete", "admin"]


# ── Users ─────────────────────────────────────────────────────────────────────

@admin_required
def users(request):
    page_size = getattr(settings, "PAGE_SIZE", 20)
    search    = request.GET.get("q", "").strip()
    page      = int(request.GET.get("page", 1))

    qs = User.objects.select_related("role").order_by("-created_at")
    if search:
        qs = qs.filter(Q(username__icontains=search) | Q(email__icontains=search))

    total = qs.count()
    users_page = qs[(page - 1) * page_size : page * page_size]
    roles = Role.objects.all()

    return render(request, "admin/users.html", {
        "users":  users_page,
        "total":  total,
        "page":   page,
        "roles":  roles,
        "search": search,
    })


@admin_required
def create_user(request):
    roles = Role.objects.all()
    error = None

    if request.method == "POST":
        username    = request.POST.get("username", "").strip()
        email       = request.POST.get("email", "").strip()
        password    = request.POST.get("password", "")
        role_id     = request.POST.get("role_id")
        must_change = request.POST.get("must_change_pw") == "on"

        if not all([username, email, password, role_id]):
            error = "All fields are required."
        elif len(password) < 8:
            error = "Password must be at least 8 characters."
        elif User.objects.filter(Q(username=username) | Q(email=email)).exists():
            error = "Username or email already exists."
        else:
            try:
                role = Role.objects.get(pk=role_id)
                user = User.objects.create_user(
                    username=username, email=email, password=password,
                    role=role, must_change_pw=must_change,
                    created_by=request.user,
                )
                log_action(request.user.id, request.user.username,
                           "user.create", target=f"user:{user.id}",
                           detail=f"Created '{username}' with role {role.name}")
                notify_user(
                    user, f"Welcome, {username}! Your account was created with the '{role.name}' role.",
                    module="core", verb="user.created", level="success",
                    link="/",
                )
                notify_user(
                    request.user, f"User '{username}' created successfully.",
                    module="core", verb="user.created", level="success",
                    link="/admin/users/",
                )
                return redirect("/admin/users/")
            except Exception as e:
                error = str(e)

    return render(request, "admin/user_form.html",
                  {"roles": roles, "error": error, "user_obj": None, "mode": "create"})


@admin_required
def edit_user(request, user_id):
    target = get_object_or_404(User.objects.select_related("role"), pk=user_id)
    roles  = Role.objects.all()
    error  = None

    if target.role_name == "super_admin" and request.user.role_name != "super_admin":
        notify_user(
            request.user, "Only super admins can edit a super admin account.",
            module="core", verb="user.permission_denied", level="error",
        )
        return redirect("/admin/users/")

    if request.method == "POST":
        email     = request.POST.get("email", "").strip()
        role_id   = request.POST.get("role_id")
        is_active = request.POST.get("is_active") == "on"

        if User.objects.filter(email=email).exclude(pk=user_id).exists():
            error = "Email already in use by another account."
        else:
            target.email     = email
            target.role_id   = role_id
            target.is_active = is_active
            target.save(update_fields=["email", "role_id", "is_active"])
            log_action(request.user.id, request.user.username,
                       "user.edit", target=f"user:{user_id}",
                       detail="Updated email/role/active")
            notify_user(
                request.user, "User updated.",
                module="core", verb="user.updated", level="success",
            )
            return redirect("/admin/users/")

    return render(request, "admin/user_form.html",
                  {"roles": roles, "error": error, "user_obj": target, "mode": "edit"})


@admin_required
def reset_password(request, user_id):
    """
    Password reset is an important security event - notify both the admin and the affected user.
    Also logged in audit log.
    """
    if request.method == "POST":
        new_pw = request.POST.get("new_password", "")
        if len(new_pw) < 8:
            notify_user(
                request.user, "Password must be at least 8 characters.",
                module="core", verb="user.password_reset_error", level="error",
            )
        else:
            target = get_object_or_404(User, pk=user_id)
            target.set_password(new_pw)
            target.must_change_pw = True
            target.save(update_fields=["password", "must_change_pw"])
            log_action(request.user.id, request.user.username,
                       "user.reset_password", target=f"user:{user_id}")
            notify_user(
                target, "Your password was reset by an administrator. You'll need to set a new one on next login.",
                module="core", verb="user.reset_password", level="warning",
            )
            notify_user(
                request.user, "Password reset. User must change it on next login.",
                module="core", verb="user.reset_password", level="success",
            )
    return redirect(f"/admin/users/{user_id}/edit/")


@admin_required
def toggle_active(request, user_id):
    """
    User activation/deactivation is an important administrative action.
    Notify the affected user and the admin. Also logged in audit log.
    Error notifications are also appropriate here.
    """
    if request.method == "POST":
        target = get_object_or_404(User.objects.select_related("role"), pk=user_id)
        if target.pk == request.user.pk:
            notify_user(
                request.user, "You cannot deactivate your own account.",
                module="core", verb="user.self_deactivate_denied", level="error",
            )
        elif target.role_name == "super_admin" and request.user.role_name != "super_admin":
            notify_user(
                request.user, "Only super admins can deactivate a super admin.",
                module="core", verb="user.permission_denied", level="error",
            )
        else:
            target.is_active = not target.is_active
            target.save(update_fields=["is_active"])
            action = "user.activate" if target.is_active else "user.deactivate"
            verb   = "activated" if target.is_active else "deactivated"
            log_action(request.user.id, request.user.username,
                       action, target=f"user:{user_id}")
            notify_user(
                target,
                "Your account has been reactivated." if target.is_active
                else "Your account has been deactivated. Contact an administrator for details.",
                module="core", verb=action,
                level="success" if target.is_active else "danger",
            )
            notify_user(
                request.user, f"User '{target.username}' {verb}.",
                module="core", verb=action, level="success" if target.is_active else "danger",
            )
    return redirect("/admin/users/")


# ── Roles ─────────────────────────────────────────────────────────────────────

@admin_required
def roles(request):
    all_roles = Role.objects.annotate(user_count=Count("users")).order_by("-is_system", "name")
    return render(request, "admin/roles.html", {"roles": all_roles})


@admin_required
def create_role(request):
    error = None
    if request.method == "POST":
        name = request.POST.get("name", "").strip()
        desc = request.POST.get("description", "").strip()
        if not name:
            error = "Role name is required."
        elif Role.objects.filter(name=name).exists():
            error = f"Role '{name}' already exists."
        else:
            role = Role.objects.create(name=name, description=desc, created_by=request.user)
            log_action(request.user.id, request.user.username,
                       "role.create", target=f"role:{role.id}",
                       detail=f"Created role '{name}'")
            notify_user(
                request.user, f"Role '{name}' created.",
                module="core", verb="role.created", level="success",
            )
            return redirect(f"/admin/roles/{role.id}/permissions/")
    return render(request, "admin/role_form.html", {"error": error, "role": None})


@admin_required
def edit_role(request, role_id):
    role  = get_object_or_404(Role, pk=role_id)
    error = None
    if request.method == "POST":
        if role.is_system:
            notify_user(
                request.user, "System roles cannot be modified.",
                module="core", verb="role.system_role_denied", level="error",
            )
        else:
            role.description = request.POST.get("description", "").strip()
            role.save(update_fields=["description"])
            log_action(request.user.id, request.user.username,
                       "role.edit", target=f"role:{role_id}")
            notify_user(
                request.user, "Role updated.",
                module="core", verb="role.updated", level="success",
            )
            return redirect("/admin/roles/")
    return render(request, "admin/role_form.html", {"error": error, "role": role})


@admin_required
def edit_role_permissions(request, role_id):
    role = get_object_or_404(Role, pk=role_id)

    if role.name == "super_admin":
        notify_user(
            request.user, "Super admin permissions cannot be modified.",
            module="core", verb="role.permission_denied", level="info",
        )
        return redirect("/admin/roles/")

    modules = Module.objects.filter(is_enabled=True).order_by("sort_order")
    # Build {module_id: set(actions)} for current role
    existing = {}
    for rp in RolePermission.objects.filter(role=role).select_related("module"):
        existing.setdefault(rp.module_id, set()).add(rp.action)

    modules_with_perms = [
        {"module": m, "actions": existing.get(m.id, set())}
        for m in modules
    ]

    if request.method == "POST":
        # Parse checkboxes: perm_<module_id>_<action>
        new_perms = {}
        for key in request.POST:
            if key.startswith("perm_"):
                parts = key.split("_")
                if len(parts) == 3:
                    _, mod_id, action = parts
                    if action in ALL_ACTIONS:
                        new_perms.setdefault(int(mod_id), []).append(action)

        RolePermission.objects.filter(role=role).delete()
        RolePermission.objects.bulk_create([
            RolePermission(role=role, module_id=mod_id, action=action)
            for mod_id, actions in new_perms.items()
            for action in actions
        ], ignore_conflicts=True)

        log_action(request.user.id, request.user.username,
                   "permission.update", target=f"role:{role_id}",
                   detail=f"Updated permissions for {len(new_perms)} modules")
        notify_role(
            role.name, f"Your role's permissions were updated by {request.user.username}.",
            module="core", verb="permission.update", level="warning",
            link="/admin/roles/",
        )
        notify_user(
            request.user, "Permissions updated.",
            module="core", verb="permission.update", level="success",
        )
        return redirect("/admin/roles/")

    return render(request, "admin/role_permissions.html",
                  {"role": role, "modules": modules_with_perms, "all_actions": ALL_ACTIONS})


@admin_required
def delete_role(request, role_id):
    if request.method == "POST":
        role = get_object_or_404(Role, pk=role_id)
        if role.is_system:
            notify_user(
                request.user, "System roles cannot be deleted.",
                module="core", verb="role.delete_denied", level="error",
            )
        elif role.users.exists():
            count = role.users.count()
            notify_user(
                request.user, f"Cannot delete: {count} user(s) are assigned this role.",
                module="core", verb="role.delete_denied", level="error",
            )
        else:
            name = role.name
            role.delete()
            log_action(request.user.id, request.user.username,
                       "role.delete", target=f"role:{role_id}",
                       detail=f"Deleted role '{name}'")
            notify_user(
                request.user, "Role deleted.",
                module="core", verb="role.deleted", level="success",
            )
    return redirect("/admin/roles/")


# ── Modules ───────────────────────────────────────────────────────────────────

@super_admin_required
def modules_view(request):
    all_mods = Module.objects.order_by("sort_order")
    return render(request, "admin/modules.html", {"modules": all_mods})


@super_admin_required
def toggle_module(request, module_id):
    if request.method == "POST":
        module  = get_object_or_404(Module, pk=module_id)
        enabled = request.POST.get("enabled") == "1"
        module.is_enabled = enabled
        module.save(update_fields=["is_enabled"])
        action = "module.enable" if enabled else "module.disable"
        log_action(request.user.id, request.user.username,
                   action, target=f"module:{module_id}")
        notify_user(
            request.user, f"Module {'enabled' if enabled else 'disabled'}.",
            module="core", verb=action, level="success",
        )
    return redirect("/admin/modules/")


# ── Audit log ─────────────────────────────────────────────────────────────────

@admin_required
def audit_log(request):
    limit  = 50
    page   = int(request.GET.get("page", 1))
    offset = (page - 1) * limit

    entries = (
        AuditLog.objects
        .select_related("user")
        .order_by("-timestamp")[offset : offset + limit]
    )
    total = AuditLog.objects.count()

    has_next_page = (page*limit) < total

    return render(request, "admin/audit_log.html", {
        "entries": entries,
        "total":   total,
        "page":    page,
        "limit":   limit,
        "has_next_page": has_next_page,
    })
