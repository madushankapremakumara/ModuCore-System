"""
modules/inventory/apps.py

Django AppConfig for the Inventory module.

MODULE_META is a project-specific convention (not a Django built-in) read
by core/module_registry.py's sync_all_modules(), which runs automatically
after every `manage.py migrate`. It upserts a matching row in the `Module`
DB table so the sidebar/permissions system knows this module exists —
without it, this app would be installed but invisible in the UI and no
one could be granted permission to use it.

If you ever rename this module again: update `name`/`label` here, add a
matching `db_table` override in models.py so existing data isn't lost (see
the note at the top of models.py), and update `installed_modules` in
settings.toml. See docs/MODULE_DEVELOPMENT_GUIDE.md for the full checklist.
"""
from django.apps import AppConfig


class InventoryConfig(AppConfig):
    name  = "modules.inventory"   # Python import path
    label = "inventory"           # short internal name — used as the app_label,
                                  # in Module.slug lookups, and as the "module"
                                  # half of permission strings like "inventory.edit"
    default_auto_field = "django.db.models.BigAutoField"

    MODULE_META = {
        "slug":        "inventory",   # must match `label` above
        "name":        "Inventory",   # human-readable name shown in the sidebar
        "description": "Manage office assets: fixed furniture, portable tools, and consumable supplies.",
        "version":     "1.0.0",
        "icon":        "package",     # Feather icon name, rendered in the sidebar
        "menu_order":  50,            # lower numbers appear higher in the sidebar
    }
