from django.apps import AppConfig


class InventoryConfig(AppConfig):
    name  = "modules.inventory"
    label = "inventory"
    default_auto_field = "django.db.models.BigAutoField"

    MODULE_META = {
        "slug":        "inventory",
        "name":        "Inventory",
        "description": "Manage office assets: fixed furniture, portable tools, and consumable supplies.",
        "version":     "1.0.0",
        "icon":        "package",
        "menu_order":  50,
    }
