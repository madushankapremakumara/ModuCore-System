"""
moducore/urls.py — Root URL configuration with auto module registration.
"""
import importlib
from django.apps import apps
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static

urlpatterns = [
    path("",              include("core.urls.dashboard")),
    path("auth/",         include("core.urls.auth")),
    path("admin/",        include("core.urls.admin")),
    path("network/",      include("core.urls.network")),
    path("notifications/", include("core.urls.notifications")),
]

# ── Auto-register module URLs ─────────────────────────────────────────────────
# Each AppConfig with MODULE_META gets its urls.py mounted at /m/<slug>/
for app_cfg in apps.get_app_configs():
    if not hasattr(app_cfg, "MODULE_META"):
        continue
    slug = app_cfg.MODULE_META["slug"]
    try:
        mod_urls = importlib.import_module(f"modules.{slug}.urls")
        urlpatterns.append(path(f"m/{slug}/", include(mod_urls)))
    except ModuleNotFoundError:
        pass

# ── Error handlers ────────────────────────────────────────────────────────────
handler403 = "core.views.errors.forbidden"
handler404 = "core.views.errors.not_found"
handler500 = "core.views.errors.server_error"

if settings.DEBUG:
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATICFILES_DIRS[0])
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
