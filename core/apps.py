from django.apps import AppConfig


class CoreConfig(AppConfig):
    name = "core"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self):
        from django.db.models.signals import post_migrate
        post_migrate.connect(_sync_modules_after_migrate, sender=self)


def _sync_modules_after_migrate(sender, **kwargs):
    """Sync MODULE_META into DB after every migrate run (safe timing)."""
    try:
        from core.module_registry import sync_all_modules
        sync_all_modules()
    except Exception:
        pass
