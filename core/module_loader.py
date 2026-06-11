"""
core/module_loader.py — Discover, load, and register Flask modules dynamically.

Each module lives in modules/<slug>/__init__.py and must expose:
    MODULE_META = {
        "slug":        "reports",
        "name":        "Reports",
        "description": "...",
        "version":     "1.0.0",
        "icon":        "bar-chart-2",   # Feather icon name
    }
    blueprint = Blueprint(...)          # Flask Blueprint

The loader:
  1. Scans modules/ directory
  2. Imports each package
  3. Reads MODULE_META and registers/updates module in DB
  4. Registers the blueprint with the Flask app
"""
import importlib
import pkgutil
from pathlib import Path
from flask import Flask
from db.database import query, execute
import modules as modules_pkg


def discover_and_register(app: Flask):
    """Call this once during app startup."""
    modules_path = Path(modules_pkg.__file__).parent

    for finder, name, ispkg in pkgutil.iter_modules([str(modules_path)]):
        if not ispkg:
            continue

        module_import = f"modules.{name}"
        try:
            mod = importlib.import_module(module_import)
        except Exception as e:
            app.logger.warning(f"[module_loader] Failed to import '{module_import}': {e}")
            continue

        meta = getattr(mod, "MODULE_META", None)
        blueprint = getattr(mod, "blueprint", None)

        if not meta or not blueprint:
            app.logger.warning(
                f"[module_loader] Module '{name}' missing MODULE_META or blueprint — skipped."
            )
            continue

        slug = meta["slug"]

        # Run pending migrations before registering
        try:
            from core.module_installer import run_migrations
            ok, err, ran = run_migrations(slug)
            if ran:
                app.logger.info(f"[module_loader] '{slug}' applied migrations: {ran}")
            if not ok:
                app.logger.error(f"[module_loader] Migration error for '{slug}': {err}")
        except Exception as mig_exc:
            app.logger.warning(f"[module_loader] Could not run migrations for '{slug}': {mig_exc}")

        # Upsert module record in DB
        existing = query("SELECT id FROM modules WHERE slug=?", (slug,), one=True)
        if existing:
            execute(
                "UPDATE modules SET name=?, description=?, version=?, icon=?, "
                "install_status='ok' WHERE slug=?",
                (meta["name"], meta.get("description",""),
                 meta.get("version","1.0.0"), meta.get("icon","grid"), slug)
            )
        else:
            execute(
                "INSERT INTO modules "
                "(slug, name, description, version, icon, is_enabled, sort_order, install_status) "
                "VALUES (?,?,?,?,?,1,100,'ok')",
                (slug, meta["name"], meta.get("description",""),
                 meta.get("version","1.0.0"), meta.get("icon","grid"))
            )

        # Register blueprint
        url_prefix = f"/m/{slug}"
        app.register_blueprint(blueprint, url_prefix=url_prefix)
        app.logger.info(f"[module_loader] Registered module '{meta['name']}' at {url_prefix}")


def get_enabled_modules_for_user(user_role_id: int) -> list:
    """Return enabled modules the current role can at least view."""
    return query(
        "SELECT DISTINCT m.slug, m.name, m.icon, m.sort_order "
        "FROM modules m "
        "JOIN role_permissions rp ON rp.module_id = m.id "
        "WHERE m.is_enabled = 1 AND rp.role_id = ? AND rp.action = 'view' "
        "ORDER BY m.sort_order",
        (user_role_id,)
    )


def get_all_modules() -> list:
    return query("SELECT * FROM modules ORDER BY sort_order")


def toggle_module(module_id: int, enabled: bool, actor_id: int):
    from core.audit import log_action
    execute("UPDATE modules SET is_enabled=? WHERE id=?", (int(enabled), module_id))
    action = "module.enable" if enabled else "module.disable"
    log_action(user_id=actor_id, username=None,
               action=action, target=f"module:{module_id}")
