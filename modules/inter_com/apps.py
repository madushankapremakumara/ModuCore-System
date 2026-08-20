"""
modules/inter_com/apps.py
Inter-Com module configuration — Internal Communication & Messaging System.
"""
from django.apps import AppConfig
from django.db.models.signals import post_migrate


class InterComConfig(AppConfig):
    name  = "modules.inter_com"
    label = "inter_com"
    default_auto_field = "django.db.models.BigAutoField"

    MODULE_META = {
        "slug":        "inter_com",
        "name":        "Inter-Com",
        "description": "Internal communication system with messaging, channels, and announcements.",
        "version":     "1.0.0",
        "icon":        "message-square",
        "menu_order":  50,
    }

    def ready(self):
        from modules.inter_com.seed import seed_defaults
        post_migrate.connect(seed_defaults, sender=self)
