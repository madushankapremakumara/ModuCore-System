from django.apps import AppConfig


class ProductionConfig(AppConfig):
    name = "modules.production"
    label = "production"
    default_auto_field = "django.db.models.BigAutoField"

    MODULE_META = {
        "slug": "production",
        "name": "Production",
        "description": "Manage production orders, track progress, and store product details.",
        "version": "1.0.0",
        "icon": "settings",
        "menu_order": 45,
    }
