"""
core/module_installer.py
Handles the full lifecycle of installing, updating, and removing modules.

Flow for install/update:
  1. validate_zip()       — structural checks on the uploaded zip
  2. extract_module()     — unzip to modules/{slug}/ (overwrites for updates)
  3. run_migrations()     — apply pending SQL files in order
  4. register_module()    — upsert modules table, mark pending_restart
  On any error after extraction → cleanup_extraction()

Flow for uninstall:
  - drop_data=True  → DROP TABLE every table prefixed with {slug}_
  - drop_data=False → disable the module, keep all data intact
"""
import hashlib
import importlib
import os
import re
import shutil
import sqlite3
import zipfile
from pathlib import Path
from typing import Optional

from config import Config
from db.database import get_connection, execute, query
from core.audit import log_action

MODULES_DIR = Config.MODULES_DIR
ALLOWED_SLUG = re.compile(r'^[a-z][a-z0-9_]{1,48}$')


# ── Helpers ───────────────────────────────────────────────────────────────────

def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


def _applied_migrations(slug: str) -> dict:
    """Return {filename: checksum} for already-applied migrations."""
    rows = query(
        "SELECT filename, checksum FROM module_migrations WHERE module_slug=?",
        (slug,)
    )
    return {r["filename"]: r["checksum"] for r in rows}


def _migration_files(slug: str) -> list[Path]:
    """Return sorted list of .sql files in modules/{slug}/migrations/."""
    mig_dir = MODULES_DIR / slug / "migrations"
    if not mig_dir.exists():
        return []
    files = sorted(
        f for f in mig_dir.iterdir()
        if f.suffix == ".sql" and re.match(r"^\d{3}_", f.name)
    )
    return files


# ── Step 1: Validate ──────────────────────────────────────────────────────────

def validate_zip(zip_path: Path) -> tuple[bool, str, Optional[str]]:
    """
    Validate uploaded zip before touching the filesystem.
    Returns (ok, error_message, detected_slug).
    """
    if not zipfile.is_zipfile(zip_path):
        return False, "Uploaded file is not a valid zip archive.", None

    with zipfile.ZipFile(zip_path) as zf:
        names = zf.namelist()

        # Security: reject path traversal
        for name in names:
            if ".." in name or name.startswith("/"):
                return False, "Zip contains unsafe paths (path traversal detected).", None

        # Must have exactly one top-level folder
        top_dirs = {n.split("/")[0] for n in names if "/" in n}
        if len(top_dirs) != 1:
            return False, "Zip must contain exactly one top-level folder (the module slug).", None

        slug = top_dirs.pop()

        if not ALLOWED_SLUG.match(slug):
            return False, (
                f"Module slug '{slug}' is invalid. "
                "Use lowercase letters, digits, and underscores only (e.g. my_module)."
            ), None

        # Reserved slugs
        if slug in ("core", "db", "routes", "static", "templates"):
            return False, f"'{slug}' is a reserved system name.", None

        # Must have __init__.py
        init_path = f"{slug}/__init__.py"
        if init_path not in names:
            return False, f"Missing required file: {init_path}", None

        # Read __init__.py and check for MODULE_META and blueprint
        init_src = zf.read(init_path).decode("utf-8", errors="replace")
        if "MODULE_META" not in init_src:
            return False, "__init__.py must define MODULE_META dict.", None
        if "blueprint" not in init_src:
            return False, "__init__.py must define a Flask blueprint.", None

        # Must have migrations/ folder with at least 001_*.sql
        mig_files = [n for n in names if re.match(rf"{slug}/migrations/\d{{3}}_.*\.sql$", n)]
        if not mig_files:
            return False, (
                f"Missing migrations/ folder. "
                f"Create {slug}/migrations/001_create_tables.sql "
                "even if your module needs no tables (it can be empty with a comment)."
            ), None

        return True, "", slug


# ── Step 2: Extract ───────────────────────────────────────────────────────────

def extract_module(zip_path: Path, slug: str) -> tuple[bool, str]:
    """
    Extract module zip to modules/{slug}/.
    For updates: removes the existing folder first (keeping DB data intact).
    """
    target = MODULES_DIR / slug

    # Back up __pycache__ check — remove cleanly
    if target.exists():
        shutil.rmtree(target)

    try:
        with zipfile.ZipFile(zip_path) as zf:
            zf.extractall(MODULES_DIR)
    except Exception as exc:
        # Clean up partial extraction
        if target.exists():
            shutil.rmtree(target, ignore_errors=True)
        return False, f"Extraction failed: {exc}"

    if not target.exists():
        return False, "Extraction produced no output folder."

    return True, ""


# ── Step 3: Run migrations ────────────────────────────────────────────────────

def run_migrations(slug: str) -> tuple[bool, str, list[str]]:
    """
    Run all pending migration files for the module in filename order.
    Returns (ok, error_message, list_of_applied_filenames).

    On failure: the migration that failed is rolled back (SQLite transaction).
    Already-applied migrations are skipped.
    Checksum mismatch on an applied file raises an error.
    """
    applied = _applied_migrations(slug)
    files   = _migration_files(slug)
    ran     = []

    if not files:
        return True, "", ran

    conn = get_connection()
    try:
        for mig in files:
            fname    = mig.name
            checksum = _sha256(mig)
            sql      = mig.read_text(encoding="utf-8")

            if fname in applied:
                # Already applied — verify checksum hasn't changed
                if applied[fname] != checksum:
                    return False, (
                        f"Checksum mismatch on already-applied migration '{fname}'. "
                        "Do not edit migration files after they have been applied."
                    ), ran
                continue  # skip — already done

            # Run inside a savepoint so we can roll back just this migration
            try:
                conn.execute("BEGIN")
                conn.executescript(sql)
                conn.execute(
                    "INSERT INTO module_migrations (module_slug, filename, checksum) VALUES (?,?,?)",
                    (slug, fname, checksum)
                )
                conn.commit()
                ran.append(fname)
            except sqlite3.Error as exc:
                conn.rollback()
                return False, f"Migration '{fname}' failed: {exc}", ran

    finally:
        conn.close()

    return True, "", ran


# ── Cleanup on failure ────────────────────────────────────────────────────────

def cleanup_extraction(slug: str):
    """Remove extracted module folder. Called when migration fails."""
    target = MODULES_DIR / slug
    if target.exists():
        shutil.rmtree(target, ignore_errors=True)


# ── Step 4: Register in DB ────────────────────────────────────────────────────

def register_module_in_db(slug: str, actor_id: int) -> int:
    """
    Upsert the module record. Reads MODULE_META from the extracted files.
    Marks status as pending_restart.
    Returns the module DB id.
    """
    # Import meta from extracted module
    import importlib, sys
    mod_import = f"modules.{slug}"
    # Force reimport in case it was loaded before
    if mod_import in sys.modules:
        del sys.modules[mod_import]

    try:
        mod = importlib.import_module(mod_import)
        meta = getattr(mod, "MODULE_META", {})
    except Exception:
        meta = {}

    name        = meta.get("name", slug.replace("_", " ").title())
    description = meta.get("description", "")
    version     = meta.get("version", "1.0.0")
    icon        = meta.get("icon", "grid")

    existing = query("SELECT id FROM modules WHERE slug=?", (slug,), one=True)
    if existing:
        execute(
            "UPDATE modules SET name=?, description=?, version=?, icon=?, "
            "install_status='pending_restart', installed_at=datetime('now'), installed_by=? "
            "WHERE slug=?",
            (name, description, version, icon, actor_id, slug)
        )
        mod_id = existing["id"]
        action = "module.update"
    else:
        mod_id = execute(
            "INSERT INTO modules "
            "(slug, name, description, version, icon, is_enabled, sort_order, "
            " install_status, installed_at, installed_by) "
            "VALUES (?,?,?,?,?,0,100,'ok',datetime('now'),?)",
            (slug, name, description, version, icon, actor_id)
        )
        action = "module.install"

    log_action(
        user_id=actor_id, username=None,
        action=action, target=f"module:{mod_id}",
        detail=f"slug={slug} version={version}"
    )
    return mod_id


# ── Full install pipeline ─────────────────────────────────────────────────────

def install_module(zip_path: Path, actor_id: int) -> dict:
    """
    Run the full install pipeline. Returns a result dict:
    {
        ok: bool,
        slug: str | None,
        error: str | None,
        migrations_applied: [str],
        is_update: bool,
    }
    """
    result = {
        "ok": False,
        "slug": None,
        "error": None,
        "migrations_applied": [],
        "is_update": False,
    }

    # 1. Validate
    ok, err, slug = validate_zip(zip_path)
    if not ok:
        result["error"] = err
        return result
    result["slug"] = slug

    # Detect update vs fresh install
    existing = query("SELECT id FROM modules WHERE slug=?", (slug,), one=True)
    result["is_update"] = bool(existing)

    # 2. Extract
    ok, err = extract_module(zip_path, slug)
    if not ok:
        result["error"] = err
        return result

    # 3. Run migrations
    ok, err, ran = run_migrations(slug)
    result["migrations_applied"] = ran
    if not ok:
        cleanup_extraction(slug)
        # Mark as failed in DB if module record exists
        if existing:
            execute(
                "UPDATE modules SET install_status='install_failed' WHERE slug=?",
                (slug,)
            )
        result["error"] = f"Migration error — install rolled back. {err}"
        return result

    # 4. Register in DB
    register_module_in_db(slug, actor_id)

    result["ok"] = True
    return result


# ── Uninstall ─────────────────────────────────────────────────────────────────

def uninstall_module(module_id: int, drop_data: bool, actor_id: int) -> tuple[bool, str]:
    """
    Remove a module.
    drop_data=True  → DROP all tables prefixed with {slug}_, delete migrations records,
                       delete folder, delete module row.
    drop_data=False → Set is_enabled=0, leave data and folder intact.
    """
    mod = query("SELECT * FROM modules WHERE id=?", (module_id,), one=True)
    if not mod:
        return False, "Module not found."

    slug = mod["slug"]

    if drop_data:
        conn = get_connection()
        try:
            # Find all tables belonging to this module
            tables = [
                r[0] for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE ?",
                    (f"{slug}_%",)
                ).fetchall()
            ]
            conn.execute("BEGIN")
            for tbl in tables:
                conn.execute(f'DROP TABLE IF EXISTS "{tbl}"')
            conn.execute(
                "DELETE FROM module_migrations WHERE module_slug=?", (slug,)
            )
            conn.execute(
                "DELETE FROM role_permissions WHERE module_id=?", (module_id,)
            )
            conn.execute("DELETE FROM modules WHERE id=?", (module_id,))
            conn.commit()

            # Remove module folder
            target = MODULES_DIR / slug
            if target.exists():
                shutil.rmtree(target, ignore_errors=True)

            log_action(
                user_id=actor_id, username=None,
                action="module.uninstall_drop",
                target=f"module:{module_id}",
                detail=f"Dropped tables: {tables}"
            )
        except Exception as exc:
            conn.rollback()
            return False, f"Uninstall failed: {exc}"
        finally:
            conn.close()

    else:
        # Soft disable — keep data and folder
        execute(
            "UPDATE modules SET is_enabled=0 WHERE id=?",
            (module_id,)
        )
        log_action(
            user_id=actor_id, username=None,
            action="module.uninstall_soft",
            target=f"module:{module_id}",
            detail="Disabled, data retained"
        )

    return True, ""
