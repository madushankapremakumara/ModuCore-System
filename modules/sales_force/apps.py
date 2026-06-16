from django.apps import AppConfig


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
