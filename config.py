"""
config.py — Central application configuration
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).parent

class Config:
    # Flask
    SECRET_KEY      = os.environ.get("SECRET_KEY", "change-me-in-production-please")
    DEBUG           = os.environ.get("FLASK_DEBUG", "0") == "1"

    # Database
    DB_PATH         = os.environ.get("DB_PATH", str(BASE_DIR / "db" / "app.db"))

    # JWT
    JWT_EXPIRY_HOURS = int(os.environ.get("JWT_EXPIRY_HOURS", "8"))

    # Modules directory
    MODULES_DIR     = BASE_DIR / "modules"

    # Pagination
    PAGE_SIZE       = 20

    # System role names (protected)
    SYSTEM_ROLES    = {"super_admin", "admin"}
