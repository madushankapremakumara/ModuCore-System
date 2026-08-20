"""
core/backends.py — ModuleCore authentication backend.

Wires our RolePermission table into Django's has_perm() system.
Usage:  user.has_perm("reports.view")
        user.has_perm("sample_inventory.create")
"""
from django.contrib.auth.backends import ModelBackend
from core.models import RolePermission


class ModuleCoreAuthBackend(ModelBackend):
    """
    Authenticates against core.User (username + password).
    Also resolves module-level permissions via RolePermission.
    """

    def authenticate(self, request, username=None, password=None, **kwargs):
        from core.models import User
        try:
            user = User.objects.select_related("role").get(username=username)
        except User.DoesNotExist:
            return None
        if not user.is_active:
            return None
        if user.check_password(password):
            return user
        return None

    def has_perm(self, user_obj, perm, obj=None):
        """
        perm format: "<module_slug>.<action>"
        e.g.  "reports.view", "sample_inventory.delete"
        """
        if not user_obj.is_active:
            return False

        # super_admin has all permissions
        if user_obj.role_name == "super_admin":
            return True

        if "." not in perm:
            return False

        module_slug, action = perm.rsplit(".", 1)
        if not user_obj.role_id:
            return False

        return RolePermission.objects.filter(
            role_id=user_obj.role_id,
            module__slug=module_slug,
            module__is_enabled=True,
            action=action,
        ).exists()

    def get_all_permissions(self, user_obj, obj=None):
        """Return set of "slug.action" strings for the user's role."""
        if not user_obj.is_active or not user_obj.role_id:
            return set()
        if user_obj.role_name == "super_admin":
            from core.models import Module
            perms = set()
            for mod in Module.objects.filter(is_enabled=True).values_list("slug", flat=True):
                for action in ("view", "create", "edit", "delete", "admin"):
                    perms.add(f"{mod}.{action}")
            return perms

        rows = RolePermission.objects.filter(
            role_id=user_obj.role_id,
            module__is_enabled=True,
        ).select_related("module").values_list("module__slug", "action")
        return {f"{slug}.{action}" for slug, action in rows}
