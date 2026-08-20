from django.urls import path
from core.views import admin as v

urlpatterns = [
    # Users
    path("users/",                          v.users,            name="admin_users"),
    path("users/new/",                      v.create_user,      name="admin_create_user"),
    path("users/<int:user_id>/edit/",       v.edit_user,        name="admin_edit_user"),
    path("users/<int:user_id>/reset-pw/",   v.reset_password,   name="admin_reset_password"),
    path("users/<int:user_id>/toggle/",     v.toggle_active,    name="admin_toggle_active"),
    # Roles
    path("roles/",                              v.roles,                  name="admin_roles"),
    path("roles/new/",                          v.create_role,            name="admin_create_role"),
    path("roles/<int:role_id>/edit/",           v.edit_role,              name="admin_edit_role"),
    path("roles/<int:role_id>/permissions/",    v.edit_role_permissions,  name="admin_role_permissions"),
    path("roles/<int:role_id>/delete/",         v.delete_role,            name="admin_delete_role"),
    # Modules
    path("modules/",                            v.modules_view,   name="admin_modules"),
    path("modules/<int:module_id>/toggle/",     v.toggle_module,  name="admin_toggle_module"),
    # Audit
    path("audit/",                              v.audit_log,      name="admin_audit_log"),
]
