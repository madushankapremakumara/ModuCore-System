"""
routes/installer_routes.py — Module upload, install, update, uninstall
All routes restricted to super_admin only.
"""
import os
import tempfile
from pathlib import Path
from flask import (Blueprint, render_template, request, redirect,
                   url_for, flash, g, jsonify)
from core.decorators import super_admin_required
from core.module_installer import install_module, uninstall_module
from core.module_loader import get_all_modules
from db.database import query

installer_bp = Blueprint("installer", __name__, url_prefix="/admin/installer")

ALLOWED_EXTENSIONS = {".zip"}
MAX_UPLOAD_BYTES    = 20 * 1024 * 1024   # 20 MB


def _allowed_file(filename: str) -> bool:
    return Path(filename).suffix.lower() in ALLOWED_EXTENSIONS


# ── Module marketplace / list ─────────────────────────────────────────────────

@installer_bp.route("/")
@super_admin_required
def index():
    modules     = get_all_modules()
    failed      = [m for m in modules if m["install_status"] == "install_failed"]
    pending     = [m for m in modules if m["install_status"] == "pending_restart"]
    migration_counts = {}
    for mod in modules:
        cnt = query(
            "SELECT COUNT(*) AS c FROM module_migrations WHERE module_slug=?",
            (mod["slug"],), one=True
        )
        migration_counts[mod["slug"]] = cnt["c"] if cnt else 0

    return render_template(
        "admin/installer.html",
        modules=modules,
        failed=failed,
        pending=pending,
        migration_counts=migration_counts,
    )


# ── Upload & install ──────────────────────────────────────────────────────────

@installer_bp.route("/upload", methods=["POST"])
@super_admin_required
def upload():
    if "module_zip" not in request.files:
        flash("No file selected.", "danger")
        return redirect(url_for("installer.index"))

    f = request.files["module_zip"]
    if not f.filename:
        flash("No file selected.", "danger")
        return redirect(url_for("installer.index"))

    if not _allowed_file(f.filename):
        flash("Only .zip files are accepted.", "danger")
        return redirect(url_for("installer.index"))

    # Read into a temp file so we can seek / inspect safely
    try:
        with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as tmp:
            tmp_path = Path(tmp.name)
            chunk_size = 64 * 1024
            total = 0
            while True:
                chunk = f.read(chunk_size)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_UPLOAD_BYTES:
                    tmp_path.unlink(missing_ok=True)
                    flash(f"File too large. Maximum size is 20 MB.", "danger")
                    return redirect(url_for("installer.index"))
                tmp.write(chunk)
    except Exception as exc:
        flash(f"Upload failed: {exc}", "danger")
        return redirect(url_for("installer.index"))

    # Run full pipeline
    result = install_module(tmp_path, actor_id=g.user["id"])
    tmp_path.unlink(missing_ok=True)

    if not result["ok"]:
        flash(f"Installation failed: {result['error']}", "danger")
        return redirect(url_for("installer.index"))

    slug      = result["slug"]
    ran       = result["migrations_applied"]
    is_update = result["is_update"]

    action_word = "updated" if is_update else "installed"
    msg = f"Module '{slug}' {action_word} successfully."
    if ran:
        msg += f" Applied {len(ran)} migration(s): {', '.join(ran)}."
    msg += " Restart the server to activate."
    flash(msg, "success")
    return redirect(url_for("installer.index"))


# ── Migration detail ──────────────────────────────────────────────────────────

@installer_bp.route("/migrations/<slug>")
@super_admin_required
def migration_history(slug):
    mod = query("SELECT * FROM modules WHERE slug=?", (slug,), one=True)
    if not mod:
        flash("Module not found.", "danger")
        return redirect(url_for("installer.index"))

    migrations = query(
        "SELECT filename, applied_at, checksum "
        "FROM module_migrations WHERE module_slug=? ORDER BY filename",
        (slug,)
    )

    # Also list pending (on-disk but not yet applied)
    from core.module_installer import _migration_files, _applied_migrations
    applied_map = _applied_migrations(slug)
    disk_files  = _migration_files(slug)
    pending = [f.name for f in disk_files if f.name not in applied_map]

    return render_template(
        "admin/migration_history.html",
        mod=mod,
        migrations=migrations,
        pending=pending,
    )


# ── Uninstall ─────────────────────────────────────────────────────────────────

@installer_bp.route("/uninstall/<int:module_id>", methods=["GET", "POST"])
@super_admin_required
def uninstall(module_id):
    mod = query("SELECT * FROM modules WHERE id=?", (module_id,), one=True)
    if not mod:
        flash("Module not found.", "danger")
        return redirect(url_for("installer.index"))

    # Count rows in module's tables so admin can make an informed choice
    from db.database import get_connection
    conn = get_connection()
    tables = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE ?",
        (f"{mod['slug']}_%",)
    ).fetchall()
    table_info = []
    for t in tables:
        cnt = conn.execute(f'SELECT COUNT(*) FROM "{t[0]}"').fetchone()[0]
        table_info.append({"name": t[0], "rows": cnt})
    conn.close()

    if request.method == "POST":
        choice = request.form.get("drop_data")
        if choice not in ("drop", "keep"):
            flash("Please select an option.", "warning")
            return render_template("admin/uninstall_confirm.html",
                                   mod=mod, table_info=table_info)

        drop_data = (choice == "drop")
        ok, err   = uninstall_module(module_id, drop_data, g.user["id"])

        if not ok:
            flash(f"Uninstall failed: {err}", "danger")
        else:
            if drop_data:
                flash(
                    f"Module '{mod['name']}' removed and all data dropped. "
                    "Restart the server to complete removal.",
                    "success"
                )
            else:
                flash(
                    f"Module '{mod['name']}' disabled. Data is retained and can be restored.",
                    "info"
                )
        return redirect(url_for("installer.index"))

    return render_template("admin/uninstall_confirm.html",
                           mod=mod, table_info=table_info)


# ── Mark restart done (clear pending_restart flag) ───────────────────────────

@installer_bp.route("/clear-restart/<int:module_id>", methods=["POST"])
@super_admin_required
def clear_restart_flag(module_id):
    from db.database import execute
    execute(
        "UPDATE modules SET install_status='ok' WHERE id=? AND install_status='pending_restart'",
        (module_id,)
    )
    return jsonify({"ok": True})
