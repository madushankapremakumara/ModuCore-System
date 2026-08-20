from django.apps import AppConfig
from django.db.models.signals import post_migrate


class ProductionConfig(AppConfig):
    name = "modules.production"
    label = "production"
    default_auto_field = "django.db.models.BigAutoField"

    MODULE_META = {
        "slug":        "production",
        "name":        "Production",
        "description": "Manage production orders, track progress, and store product details.",
        "version":     "1.0.0",
        "icon":        "settings",
        "menu_order":  45,
    }

    def ready(self):
        from modules.production.seed import seed_statuses
        post_migrate.connect(seed_statuses, sender=self)
