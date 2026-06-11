"""
Production Management Module — ModuCore
========================================
Roles:
  production    → confirm receipt, enter production details, update progress
  production_manager → full access to production module
  admin / super_admin → full access + form configuration

This module receives sales marked as "On Production" from the sales_force module.
Production team confirms receipt and enters customizable form data.
Tracks production progress through status timeline.
"""

import os
from functools import wraps
from flask import (Blueprint, render_template, request,
                   redirect, url_for, flash, jsonify, g, current_app)
from werkzeug.utils import secure_filename
from core.decorators import require_permission as _rp
from db.database import query, execute
from datetime import datetime

# ─── Module metadata (auto-discovered by ModuCore) ──────────────────────────

MODULE_META = {
    "slug":        "production",
    "name":        "Production",
    "description": "Manage production orders, track progress, and store product details.",
    "version":     "1.0.0",
    "icon":        "settings",
}

# Production image upload settings
PROD_IMG_FOLDER  = os.path.join('static', 'production_images')
ALLOWED_IMG_EXT  = {'png', 'jpg', 'jpeg', 'gif', 'webp'}

blueprint = Blueprint(
    "production", __name__,
    template_folder="templates"
)


# ─── Permission decorator ────────────────────────────────────────────────────

def _prod_require(action):
    """
    Drop-in for @require_permission('production', action).
    super_admin always passes.
    """
    def decorator(f):
        guarded = _rp("production", action)(f)

        @wraps(f)
        def wrapped(*args, **kwargs):
            user = getattr(g, 'user', None)
            if user:
                role = (
                    user.get('role_slug') or
                    user.get('role_name') or ''
                ).lower()
                if role == 'super_admin':
                    return f(*args, **kwargs)
            return guarded(*args, **kwargs)
        return wrapped
    return decorator


# ─── Database initialisation ────────────────────────────────────────────────

_db_ready = False


@blueprint.before_request
def _ensure_db():
    global _db_ready
    if not _db_ready:
        _init_tables()
        _db_ready = True


def _init_tables():
    """Create tables if they don't exist (fallback if migrations fail)."""
    execute("""
        CREATE TABLE IF NOT EXISTS prod_statuses (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            name        TEXT    NOT NULL UNIQUE,
            color       TEXT    NOT NULL DEFAULT '#6c757d',
            order_index INTEGER NOT NULL DEFAULT 0,
            is_system   INTEGER NOT NULL DEFAULT 0
        )
    """)
    execute("""
        CREATE TABLE IF NOT EXISTS prod_orders (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            sale_id         INTEGER NOT NULL UNIQUE REFERENCES sf_sales(id) ON DELETE CASCADE,
            status_id       INTEGER REFERENCES prod_statuses(id),
            confirmed_by    INTEGER REFERENCES users(id),
            confirmed_at    TEXT,
            created_at      TEXT DEFAULT (datetime('now', 'localtime')),
            updated_at      TEXT DEFAULT (datetime('now', 'localtime'))
        )
    """)
    execute("""
        CREATE TABLE IF NOT EXISTS prod_form_fields (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            field_name  TEXT    NOT NULL UNIQUE,
            field_label TEXT    NOT NULL,
            field_type  TEXT    NOT NULL DEFAULT 'text',
            options     TEXT,
            is_required INTEGER NOT NULL DEFAULT 0,
            sort_order  INTEGER NOT NULL DEFAULT 0,
            is_active   INTEGER NOT NULL DEFAULT 1,
            created_at  TEXT DEFAULT (datetime('now', 'localtime'))
        )
    """)
    execute("""
        CREATE TABLE IF NOT EXISTS prod_order_data (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            prod_order_id   INTEGER NOT NULL REFERENCES prod_orders(id) ON DELETE CASCADE,
            field_id        INTEGER NOT NULL REFERENCES prod_form_fields(id),
            field_value     TEXT,
            updated_by      INTEGER REFERENCES users(id),
            updated_at      TEXT DEFAULT (datetime('now', 'localtime')),
            UNIQUE(prod_order_id, field_id)
        )
    """)
    execute("""
        CREATE TABLE IF NOT EXISTS prod_timeline (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            prod_order_id   INTEGER NOT NULL REFERENCES prod_orders(id) ON DELETE CASCADE,
            status_id       INTEGER REFERENCES prod_statuses(id),
            notes           TEXT,
            created_by      INTEGER REFERENCES users(id),
            created_at      TEXT DEFAULT (datetime('now', 'localtime'))
        )
    """)
    
    # Seed default statuses
    defaults = [
        ('Received',     '#6f42c1', 1),
        ('In Progress',  '#007bff', 2),
        ('Quality Check','#fd7e14', 3),
        ('Completed',    '#28a745', 4),
        ('On Hold',      '#dc3545', 5),
    ]
    for name, color, order in defaults:
        if not query("SELECT id FROM prod_statuses WHERE name = ?", (name,)):
            execute(
                "INSERT INTO prod_statuses (name, color, order_index, is_system) VALUES (?, ?, ?, 1)",
                (name, color, order)
            )


# ─── Shared helpers ──────────────────────────────────────────────────────────

def _is_manager():
    role = (g.user.get('role_slug') or g.user.get('role_name') or '').lower()
    return 'admin' in role or 'manager' in role


def _get_pending_production_orders():
    """Get sales marked as 'On Production' that haven't been confirmed by production team."""
    rows = query("""
        SELECT s.*, 
               st.name AS status_name, st.color AS status_color,
               c.name AS customer_name, c.phone AS customer_phone,
               c.email AS customer_email, c.company AS customer_company,
               u.username AS agent_name,
               po.id AS prod_order_id, po.confirmed_at, po.confirmed_by
        FROM sf_sales s
        LEFT JOIN sf_statuses st ON st.id = s.status_id
        LEFT JOIN sf_customers c ON c.id = s.customer_id
        LEFT JOIN users u ON u.id = s.assigned_to
        LEFT JOIN prod_orders po ON po.sale_id = s.id
        WHERE st.name = 'On Production'
        ORDER BY s.created_at DESC
    """)
    return [dict(row) for row in rows] if rows else []


def _get_production_orders(status_filter=None):
    """Get all production orders with their current status."""
    conditions = ["1=1"]
    args = []
    
    if status_filter:
        conditions.append("ps.name = ?")
        args.append(status_filter)
    
    where_clause = " AND ".join(conditions)
    
    rows = query(f"""
        SELECT po.*,
               ps.name AS status_name, ps.color AS status_color,
               s.sale_ref, s.name AS sale_name, s.total_amount,
               c.name AS customer_name, c.phone AS customer_phone,
               cb.username AS confirmed_by_name,
               COALESCE((SELECT pt.created_at FROM prod_timeline pt 
                         WHERE pt.prod_order_id = po.id 
                         ORDER BY pt.created_at DESC LIMIT 1), po.created_at) AS last_updated
        FROM prod_orders po
        JOIN sf_sales s ON s.id = po.sale_id
        LEFT JOIN sf_customers c ON c.id = s.customer_id
        LEFT JOIN prod_statuses ps ON ps.id = po.status_id
        LEFT JOIN users cb ON cb.id = po.confirmed_by
        WHERE {where_clause}
        ORDER BY last_updated DESC
    """, tuple(args))
    
    return [dict(row) for row in rows] if rows else []


def _get_prod_order(prod_order_id):
    """Get a single production order with all details."""
    rows = query("""
        SELECT po.*,
               ps.name AS status_name, ps.color AS status_color,
               s.*, st.name AS sale_status_name,
               s.production_module_no, s.production_image,
               c.name AS customer_name, c.phone AS customer_phone,
               c.email AS customer_email, c.company AS customer_company,
               c.address AS customer_address,
               u.username AS agent_name,
               cb.username AS confirmed_by_name
        FROM prod_orders po
        JOIN sf_sales s ON s.id = po.sale_id
        LEFT JOIN sf_statuses st ON st.id = s.status_id
        LEFT JOIN sf_customers c ON c.id = s.customer_id
        LEFT JOIN users u ON u.id = s.assigned_to
        LEFT JOIN prod_statuses ps ON ps.id = po.status_id
        LEFT JOIN users cb ON cb.id = po.confirmed_by
        WHERE po.id = ?
    """, (prod_order_id,))
    
    if not rows:
        return None
    
    order = dict(rows[0])
    
    # Get form fields and their values
    fields = query("""
        SELECT ff.*, pod.field_value
        FROM prod_form_fields ff
        LEFT JOIN prod_order_data pod ON pod.field_id = ff.id AND pod.prod_order_id = ?
        WHERE ff.is_active = 1
        ORDER BY ff.sort_order
    """, (prod_order_id,))
    order['form_fields'] = [dict(f) for f in fields] if fields else []
    
    # Get timeline
    timeline = query("""
        SELECT pt.*, ps.name AS status_name, ps.color AS status_color,
               u.username AS created_by_name
        FROM prod_timeline pt
        LEFT JOIN prod_statuses ps ON ps.id = pt.status_id
        LEFT JOIN users u ON u.id = pt.created_by
        WHERE pt.prod_order_id = ?
        ORDER BY pt.created_at DESC
    """, (prod_order_id,))
    order['timeline'] = [dict(t) for t in timeline] if timeline else []
    
    return order


def _get_form_fields():
    """Get all active form fields for configuration."""
    rows = query("""
        SELECT * FROM prod_form_fields
        ORDER BY sort_order
    """)
    return [dict(row) for row in rows] if rows else []


def _save_prod_image(file_obj, order_id):
    """Save uploaded production image; return filename or None."""
    if not file_obj or not file_obj.filename:
        return None
    ext = file_obj.filename.rsplit('.', 1)[-1].lower()
    if ext not in ALLOWED_IMG_EXT:
        return None
    filename = f'order_{order_id}_{secure_filename(file_obj.filename)}'
    save_dir = os.path.join(current_app.root_path, PROD_IMG_FOLDER)
    os.makedirs(save_dir, exist_ok=True)
    file_obj.save(os.path.join(save_dir, filename))
    return filename


# ════════════════════════════════════════════════════════════════════════════
# DASHBOARD / LIST
# ════════════════════════════════════════════════════════════════════════════

@blueprint.route("/")
@_prod_require("view")
def index():
    """Show all production orders."""
    status_filter = request.args.get('status', '').strip()
    orders = _get_production_orders(status_filter if status_filter else None)
    statuses = query("SELECT * FROM prod_statuses ORDER BY order_index")
    
    return render_template("modules/production/index.html",
                         orders=orders,
                         statuses=statuses,
                         current_status=status_filter)


# ════════════════════════════════════════════════════════════════════════════
# PENDING ORDERS (Awaiting Confirmation)
# ════════════════════════════════════════════════════════════════════════════

@blueprint.route("/pending")
@_prod_require("view")
def pending():
    """Show sales waiting for production confirmation."""
    orders = _get_pending_production_orders()
    return render_template("modules/production/pending.html", orders=orders)


@blueprint.route("/confirm/<int:sale_id>", methods=["POST"])
@_prod_require("edit")
def confirm_order(sale_id):
    """Production team confirms receipt of a sale order."""
    from db.database import get_connection
    
    # Check if already confirmed
    existing = query("SELECT id FROM prod_orders WHERE sale_id = ?", (sale_id,))
    if existing:
        flash("Order already confirmed.", "warning")
        return redirect(url_for(".view_order", prod_order_id=existing[0]['id']))
    
    # Create production order and get the ID in the same connection
    conn = get_connection()
    try:
        cur = conn.execute("""
            INSERT INTO prod_orders (sale_id, confirmed_by, confirmed_at, status_id)
            VALUES (?, ?, datetime('now', 'localtime'), 
                    (SELECT id FROM prod_statuses WHERE name = 'Received'))
        """, (sale_id, g.user['id']))
        prod_order_id = cur.lastrowid
        
        # Add timeline entry
        conn.execute("""
            INSERT INTO prod_timeline (prod_order_id, status_id, notes, created_by)
            VALUES (?, (SELECT id FROM prod_statuses WHERE name = 'Received'), 
                    'Order confirmed by production team', ?)
        """, (prod_order_id, g.user['id']))
        
        conn.commit()
        flash("Order confirmed successfully!", "success")
    finally:
        conn.close()
    
    return redirect(url_for(".view_order", prod_order_id=prod_order_id))


# ════════════════════════════════════════════════════════════════════════════
# VIEW SINGLE ORDER
# ════════════════════════════════════════════════════════════════════════════

@blueprint.route("/order/<int:prod_order_id>")
@_prod_require("view")
def view_order(prod_order_id):
    """View a single production order with details and timeline."""
    order = _get_prod_order(prod_order_id)
    if not order:
        flash("Production order not found.", "error")
        return redirect(url_for(".index"))
    
    statuses = query("SELECT * FROM prod_statuses ORDER BY order_index")
    return render_template("modules/production/view.html", order=order, statuses=statuses)


# ════════════════════════════════════════════════════════════════════════════
# EDIT PRODUCTION DETAILS (Customizable Form)
# ════════════════════════════════════════════════════════════════════════════

@blueprint.route("/order/<int:prod_order_id>/edit", methods=["GET", "POST"])
@_prod_require("edit")
def edit_order(prod_order_id):
    """Edit production details using customizable form."""
    order = _get_prod_order(prod_order_id)
    if not order:
        flash("Production order not found.", "error")
        return redirect(url_for(".index"))
    
    if request.method == "POST":
        # Save form field values
        for field in order['form_fields']:
            field_name = field['field_name']
            value = request.form.get(field_name, '')
            
            # Handle image upload
            if field['field_type'] == 'image':
                file = request.files.get(field_name)
                if file and file.filename:
                    value = _save_prod_image(file, prod_order_id)
            
            # Save or update field value
            existing = query(
                "SELECT id FROM prod_order_data WHERE prod_order_id = ? AND field_id = ?",
                (prod_order_id, field['id'])
            )
            
            if existing:
                execute("""
                    UPDATE prod_order_data 
                    SET field_value = ?, updated_by = ?, updated_at = datetime('now', 'localtime')
                    WHERE prod_order_id = ? AND field_id = ?
                """, (value, g.user['id'], prod_order_id, field['id']))
            else:
                execute("""
                    INSERT INTO prod_order_data (prod_order_id, field_id, field_value, updated_by)
                    VALUES (?, ?, ?, ?)
                """, (prod_order_id, field['id'], value, g.user['id']))
        
        flash("Production details updated successfully!", "success")
        return redirect(url_for(".view_order", prod_order_id=prod_order_id))
    
    return render_template("modules/production/edit.html", order=order)


# ════════════════════════════════════════════════════════════════════════════
# UPDATE STATUS
# ════════════════════════════════════════════════════════════════════════════

@blueprint.route("/order/<int:prod_order_id>/update-status", methods=["POST"])
@_prod_require("edit")
def update_status(prod_order_id):
    """Update production order status and add timeline entry."""
    new_status_id = request.form.get('status_id')
    notes = request.form.get('notes', '').strip()
    
    if not new_status_id:
        flash("Please select a status.", "warning")
        return redirect(url_for(".view_order", prod_order_id=prod_order_id))
    
    # Update order status
    execute("""
        UPDATE prod_orders 
        SET status_id = ?, updated_at = datetime('now', 'localtime')
        WHERE id = ?
    """, (new_status_id, prod_order_id))
    
    # Add timeline entry
    execute("""
        INSERT INTO prod_timeline (prod_order_id, status_id, notes, created_by)
        VALUES (?, ?, ?, ?)
    """, (prod_order_id, new_status_id, notes, g.user['id']))
    
    flash("Status updated successfully!", "success")
    return redirect(url_for(".view_order", prod_order_id=prod_order_id))


# ════════════════════════════════════════════════════════════════════════════
# FORM FIELD CONFIGURATION (Admin Only)
# ════════════════════════════════════════════════════════════════════════════

@blueprint.route("/configure-form")
@_prod_require("admin")
def configure_form():
    """Configure customizable form fields (admin only)."""
    fields = _get_form_fields()
    return render_template("modules/production/configure_form.html", fields=fields)


@blueprint.route("/configure-form/add", methods=["POST"])
@_prod_require("admin")
def add_form_field():
    """Add a new form field."""
    field_name = request.form.get('field_name', '').strip().lower().replace(' ', '_')
    field_label = request.form.get('field_label', '').strip()
    field_type = request.form.get('field_type', 'text')
    is_required = 1 if request.form.get('is_required') else 0
    sort_order = request.form.get('sort_order', 0)
    options = request.form.get('options', '').strip() or None
    
    if not field_name or not field_label:
        flash("Field name and label are required.", "danger")
        return redirect(url_for(".configure_form"))
    
    try:
        execute("""
            INSERT INTO prod_form_fields 
            (field_name, field_label, field_type, options, is_required, sort_order)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (field_name, field_label, field_type, options, is_required, sort_order))
        flash("Form field added successfully!", "success")
    except Exception as e:
        flash(f"Error adding field: {str(e)}", "danger")
    
    return redirect(url_for(".configure_form"))


@blueprint.route("/configure-form/<int:field_id>/toggle", methods=["POST"])
@_prod_require("admin")
def toggle_form_field(field_id):
    """Toggle form field active/inactive."""
    field = query("SELECT is_active FROM prod_form_fields WHERE id = ?", (field_id,))
    if field:
        new_status = 0 if field[0]['is_active'] else 1
        execute("UPDATE prod_form_fields SET is_active = ? WHERE id = ?", (new_status, field_id))
        flash("Field status updated.", "success")
    
    return redirect(url_for(".configure_form"))


# ════════════════════════════════════════════════════════════════════════════
# PROGRESS TRACKING API
# ════════════════════════════════════════════════════════════════════════════

@blueprint.route("/api/order/<int:prod_order_id>/progress")
@_prod_require("view")
def get_progress(prod_order_id):
    """API endpoint to get production progress."""
    order = _get_prod_order(prod_order_id)
    if not order:
        return jsonify({"error": "Order not found"}), 404
    
    # Calculate progress percentage based on timeline
    total_stages = len(query("SELECT id FROM prod_statuses ORDER BY order_index"))
    current_stage = 1
    if order.get('status_id'):
        stage_row = query("SELECT order_index FROM prod_statuses WHERE id = ?", (order['status_id'],))
        if stage_row:
            current_stage = stage_row[0]['order_index']
    
    progress_pct = round((current_stage / total_stages) * 100) if total_stages > 0 else 0
    
    return jsonify({
        "order_id": order['id'],
        "sale_ref": order.get('sale_ref'),
        "customer": order.get('customer_name'),
        "current_status": order.get('status_name'),
        "status_color": order.get('status_color'),
        "progress_percentage": progress_pct,
        "confirmed_at": order.get('confirmed_at'),
        "last_updated": order['timeline'][0]['created_at'] if order['timeline'] else None,
        "timeline": order['timeline']
    })
