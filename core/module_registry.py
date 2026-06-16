"""
core/module_registry.py — Syncs AppConfig MODULE_META into the Module DB table.

Called once at startup from CoreConfig.ready().
No dynamic import, no Blueprint registration — Django's app registry does that.
"""
from django.apps import apps


def sync_all_modules():
    """
    For every installed AppConfig that has MODULE_META,
    upsert the corresponding Module row so the DB stays in sync
    with settings.toml's installed_modules list.
    """
    from core.models import Module

    for app_cfg in apps.get_app_configs():
        meta = getattr(app_cfg, "MODULE_META", None)
        if not meta:
            continue
        slug = meta["slug"]
        Module.objects.update_or_create(
            slug=slug,
            defaults={
                "name":        meta.get("name", slug),
                "description": meta.get("description", ""),
                "version":     meta.get("version", "1.0.0"),
                "icon":        meta.get("icon", "grid"),
                "sort_order":  meta.get("menu_order", 100),
            },
        )


def get_enabled_modules_for_user(role_id: int) -> list:
    """
    Return enabled Module objects the given role can at least view.
    Used by sidebar and dashboard.
    """
    from core.models import Module, RolePermission
    module_ids = RolePermission.objects.filter(
        role_id=role_id,
        module__is_enabled=True,
        action="view",
    ).values_list("module_id", flat=True)
    return list(
        Module.objects.filter(id__in=module_ids, is_enabled=True)
                      .order_by("sort_order")
    )
