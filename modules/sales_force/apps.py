from django.apps import AppConfig
from django.db.models.signals import post_migrate


class SalesForceConfig(AppConfig):
    name  = "modules.sales_force"
    label = "sales_force"
    default_auto_field = "django.db.models.BigAutoField"

    MODULE_META = {
        "slug":        "sales_force",
        "name":        "Sales Force",
        "description": "Manage customers, sales pipeline, payments and follow-ups.",
        "version":     "1.0.0",
        "icon":        "briefcase",
        "menu_order":  40,
    }

    def ready(self):
        from modules.sales_force.seed import seed_statuses
        post_migrate.connect(seed_statuses, sender=self)