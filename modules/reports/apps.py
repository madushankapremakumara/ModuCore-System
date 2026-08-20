from django.apps import AppConfig

class ReportsConfig(AppConfig):
    name  = "modules.reports"
    label = "reports"
    default_auto_field = "django.db.models.BigAutoField"
    MODULE_META = {
        "slug": "reports", "name": "Reports",
        "description": "Reporting and analytics",
        "version": "1.0.0", "icon": "bar-chart-2", "menu_order": 10,
    }
