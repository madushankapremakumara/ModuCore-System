"""
moducore/settings.py
"""
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

from dynaconf import Dynaconf
_cfg = Dynaconf(
    settings_file=str(BASE_DIR / "settings.toml"),
    environments=True,
    env_switcher="MODUCORE_ENV",
)

SECRET_KEY    = _cfg.SECRET_KEY
DEBUG         = _cfg.DEBUG
ALLOWED_HOSTS = _cfg.ALLOWED_HOSTS if isinstance(_cfg.ALLOWED_HOSTS, list) else [_cfg.ALLOWED_HOSTS]

_installed_modules = _cfg.get("INSTALLED_MODULES", [])

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django_extensions",
    "core",
] + [f"modules.{slug}" for slug in _installed_modules]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "core.middleware.NetworkGuardMiddleware",
    "core.middleware.CurrentUserMiddleware",
]

ROOT_URLCONF = "moducore.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.template.context_processors.static",
                "django.contrib.messages.context_processors.messages",
                "core.context_processors.inject_globals",
            ],
        },
    },
]

WSGI_APPLICATION = "moducore.wsgi.application"

_db = _cfg.get("DATABASE", {})
_db_engine = _db.get("ENGINE", "django.db.backends.sqlite3") if isinstance(_db, dict) else "django.db.backends.sqlite3"
_db_name   = _db.get("NAME", "db/app.db") if isinstance(_db, dict) else "db/app.db"

DATABASES = {
    "default": {
        "ENGINE": _db_engine,
        "NAME": BASE_DIR / _db_name,
    }
}

(BASE_DIR / "db").mkdir(exist_ok=True)

AUTH_USER_MODEL = "core.User"

AUTHENTICATION_BACKENDS = [
    "core.backends.ModuleCoreAuthBackend",
]

PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.BCryptSHA256PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]

SESSION_ENGINE         = "django.contrib.sessions.backends.db"
_sess                  = _cfg.get("SESSION", {})
SESSION_COOKIE_AGE     = _sess.get("COOKIE_AGE", 28800)     if isinstance(_sess, dict) else 28800
SESSION_COOKIE_SECURE  = _sess.get("COOKIE_SECURE", False)  if isinstance(_sess, dict) else False
SESSION_COOKIE_HTTPONLY= _sess.get("COOKIE_HTTPONLY", True)  if isinstance(_sess, dict) else True
SESSION_COOKIE_NAME    = "moducore_session"

from django.contrib.messages import constants as messages
MESSAGE_TAGS = {
    messages.DEBUG:   "debug",
    messages.INFO:    "info",
    messages.SUCCESS: "success",
    messages.WARNING: "warning",
    messages.ERROR:   "danger",
}

STATIC_URL       = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]

# Media files (uploads)
MEDIA_ROOT = BASE_DIR / "media"
MEDIA_URL = "/media/"

# Ensure media directory exists
(BASE_DIR / "media").mkdir(exist_ok=True)

PAGE_SIZE    = _cfg.get("PAGE_SIZE", 20)
SYSTEM_ROLES = _cfg.get("SYSTEM_ROLES", ["super_admin", "admin"])

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
