"""
python manage.py seed

Creates default roles, superadmin user, and seeds module records.
Safe to run multiple times (uses get_or_create).
"""
from django.core.management.base import BaseCommand
from django.db import transaction


class Command(BaseCommand):
    help = "Seed default roles, superadmin user, and module records."

    def handle(self, *args, **options):
        from core.models import Role, User, Module, RolePermission

        with transaction.atomic():
            # ── Roles ─────────────────────────────────────────────────────────
            roles_data = [
                ("super_admin", "Full system access. Cannot be modified.", True),
                ("admin",       "Manage users, roles, and modules.",       True),
                ("viewer",      "Read-only access to assigned modules.",   False),
            ]
            roles = {}
            for name, desc, is_system in roles_data:
                role, created = Role.objects.get_or_create(
                    name=name,
                    defaults={"description": desc, "is_system": is_system}
                )
                roles[name] = role
                if created:
                    self.stdout.write(f"  Created role: {name}")

            # ── Superadmin user ───────────────────────────────────────────────
            if not User.objects.filter(username="superadmin").exists():
                User.objects.create_user(
                    username="superadmin",
                    email="superadmin@system.local",
                    password="Admin@1234",
                    role=roles["super_admin"],
                    must_change_pw=True,
                )
                self.stdout.write("  Created user: superadmin / Admin@1234")
                self.stdout.write("  (You will be prompted to change the password on first login)")

            # ── Modules ───────────────────────────────────────────────────────
            # NOTE: This list only seeds default permissions for the "core" set of
            # modules below. Modules like inter_com / social_leads register their
            # own Module row automatically via MODULE_META (see
            # core/module_registry.sync_all_modules, run after every `migrate`).
            # If you add a brand-new module and want default role permissions
            # for it out of the box, add a row here too.
            modules_data = [
                ("reports",     "Reports",   "Reporting and analytics",                            "1.0.0", "bar-chart-2", True, 10),
                ("inventory",   "Inventory", "Office assets: fixed, portable & consumable stock",   "1.0.0", "package",     True, 20),
                ("sales_force", "Sales",     "Sales force management",                              "1.0.0", "users",       True, 30),
                ("production",  "Production","Manage production orders",                            "1.0.0", "settings",    True, 45),
                ("inter_com",   "Inter-Com", "Internal communication system with messaging",        "1.0.0", "message-square", True, 50),
                ("social_leads","Social Leads","Manage leads from social media campaigns",         "1.0.0", "users",       True, 60),
            ]
            modules = {}
            for slug, name, desc, ver, icon, enabled, order in modules_data:
                mod, created = Module.objects.get_or_create(
                    slug=slug,
                    defaults={"name": name, "description": desc, "version": ver,
                              "icon": icon, "is_enabled": enabled, "sort_order": order}
                )
                modules[slug] = mod
                if created:
                    self.stdout.write(f"  Created module: {slug}")

            # ── Permissions ───────────────────────────────────────────────────
            all_actions    = ["view", "create", "edit", "delete", "admin"]
            admin_actions  = ["view", "create", "edit", "delete"]
            viewer_actions = ["view"]

            role_action_map = {
                "super_admin": all_actions,
                "admin":       admin_actions,
                "viewer":      viewer_actions,
            }
            created_count = 0
            for role_name, actions in role_action_map.items():
                role = roles[role_name]
                for mod in modules.values():
                    for action in actions:
                        _, created = RolePermission.objects.get_or_create(
                            role=role, module=mod, action=action
                        )
                        if created:
                            created_count += 1
            self.stdout.write(f"  Created {created_count} permission entries")

        self.stdout.write(self.style.SUCCESS("\nSeed complete."))
