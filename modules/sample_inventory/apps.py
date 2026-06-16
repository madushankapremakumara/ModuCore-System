from django.apps import AppConfig


class SampleInventoryConfig(AppConfig):
    name  = "modules.sample_inventory"
    label = "sample_inventory"
    default_auto_field = "django.db.models.BigAutoField"

    MODULE_META = {
        "slug":        "sample_inventory",
        "name":        "Inventory",
        "description": "Stock and inventory tracking",
        "version":     "1.0.0",
        "icon":        "package",
        "menu_order":  20,
    }
