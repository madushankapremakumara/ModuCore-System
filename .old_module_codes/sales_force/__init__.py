"""
Sales Force Management Module — ModuCore
=========================================
Roles:
  sales         → create customers & sales; see own records only
  sales_manager → see all agents' records; delete payments
  admin / super_admin → full access + status management

Currency: change CURRENCY below to your preferred symbol.
"""

import os
from functools import wraps
from flask import (Blueprint, render_template, request,
                   redirect, url_for, flash, jsonify, g, abort,
                   current_app, send_from_directory)
from werkzeug.utils import secure_filename
from core.decorators import require_permission as _rp
from db.database import query, execute
from datetime import datetime

# ─── Module metadata (auto-discovered by ModuCore) ──────────────────────────

MODULE_META = {
    "slug":        "sales_force",
    "name":        "Sales Force",
    "description": "Manage customers, sales pipeline, payments and follow-ups.",
    "version":     "1.0.0",
    "icon":        "briefcase",
}

# Change to your preferred currency symbol  e.g. "$", "€", "Rs"
CURRENCY = "LKR"

# Production image upload settings
PROD_IMG_FOLDER  = os.path.join('static', 'production_images')
ALLOWED_IMG_EXT  = {'png', 'jpg', 'jpeg', 'gif', 'webp'}

blueprint = Blueprint(
    "sales_force", __name__,
    template_folder="templates"
)


# ─── Permission decorator ────────────────────────────────────────────────────

def _sf_require(action):
    """
    Drop-in for @require_permission('sales_force', action).

    super_admin always passes — fixes the case where dynamically-loaded
    module permissions are not yet seeded for super_admin in the DB.
    Every other role goes through ModuCore's normal require_permission check.
    """
    def decorator(f):
        guarded = _rp("sales_force", action)(f)   # pre-wrap once, not per call

        @wraps(f)
        def wrapped(*args, **kwargs):
            user = getattr(g, 'user', None)
            if user:
                role = (
                    user.get('role_slug') or
                    user.get('role_name') or ''
                ).lower()
                if role == 'super_admin':
                    return f(*args, **kwargs)      # bypass permission table
            return guarded(*args, **kwargs)        # normal ModuCore check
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
    execute("""
        CREATE TABLE IF NOT EXISTS sf_statuses (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            name        TEXT    NOT NULL UNIQUE,
            color       TEXT    NOT NULL DEFAULT '#6c757d',
            order_index INTEGER NOT NULL DEFAULT 0,
            is_system   INTEGER NOT NULL DEFAULT 0
        )
    """)
    execute("""
        CREATE TABLE IF NOT EXISTS sf_customers (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            name       TEXT NOT NULL,
            phone      TEXT,
            email      TEXT,
            company    TEXT,
            address    TEXT,
            notes      TEXT,
            created_by INTEGER,
            created_at TEXT DEFAULT (datetime('now', 'localtime'))
        )
    """)
    execute("""
        CREATE TABLE IF NOT EXISTS sf_sales (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            sale_ref     TEXT UNIQUE,
            name         TEXT NOT NULL,
            description  TEXT,
            total_amount REAL NOT NULL DEFAULT 0,
            status_id    INTEGER REFERENCES sf_statuses(id),
            customer_id  INTEGER REFERENCES sf_customers(id),
            assigned_to  INTEGER,
            created_by   INTEGER,
            created_at   TEXT DEFAULT (datetime('now', 'localtime')),
            updated_at   TEXT DEFAULT (datetime('now', 'localtime'))
        )
    """)
    execute("""
        CREATE TABLE IF NOT EXISTS sf_payments (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            sale_id      INTEGER NOT NULL REFERENCES sf_sales(id),
            amount       REAL    NOT NULL,
            payment_date TEXT    NOT NULL,
            reference    TEXT,
            notes        TEXT,
            recorded_by  INTEGER,
            created_at   TEXT DEFAULT (datetime('now', 'localtime'))
        )
    """)
    execute("""
        CREATE TABLE IF NOT EXISTS sf_sale_notes (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            sale_id    INTEGER NOT NULL REFERENCES sf_sales(id),
            note       TEXT    NOT NULL,
            created_by INTEGER,
            created_at TEXT DEFAULT (datetime('now', 'localtime'))
        )
    """)
    # Add item-detail columns — safe on re-run (except block swallows "duplicate column" error)
    for _col in [
        "ALTER TABLE sf_sales ADD COLUMN item_type             TEXT",
        "ALTER TABLE sf_sales ADD COLUMN unit_price            REAL DEFAULT 0",
        "ALTER TABLE sf_sales ADD COLUMN quantity              REAL DEFAULT 1",
        "ALTER TABLE sf_sales ADD COLUMN discount              REAL DEFAULT 0",
        "ALTER TABLE sf_sales ADD COLUMN discount_type         TEXT DEFAULT 'percent'",
        "ALTER TABLE sf_sales ADD COLUMN production_module_no  TEXT",
        "ALTER TABLE sf_sales ADD COLUMN production_image      TEXT",
        # invoice columns
        "ALTER TABLE sf_invoices ADD COLUMN invoice_type   TEXT DEFAULT 'final'",
        "ALTER TABLE sf_invoices ADD COLUMN deposit_amount REAL DEFAULT 0",
        "ALTER TABLE sf_invoices ADD COLUMN deposit_pct    REAL DEFAULT 50",
        # payment method columns
        "ALTER TABLE sf_payments ADD COLUMN payment_method  TEXT DEFAULT 'cash'",
        "ALTER TABLE sf_payments ADD COLUMN bank_account_id INTEGER",
        "ALTER TABLE sf_payments ADD COLUMN cheque_no       TEXT",
    ]:
        try:
            execute(_col)
        except Exception:
            pass  # column already exists

    execute("""
        CREATE TABLE IF NOT EXISTS sf_leaderboard_members (
            id       INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id  INTEGER NOT NULL UNIQUE,
            added_by INTEGER,
            added_at TEXT DEFAULT (datetime('now', 'localtime'))
        )
    """)
    execute("""
        CREATE TABLE IF NOT EXISTS sf_additional_charges (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            sale_id     INTEGER NOT NULL REFERENCES sf_sales(id) ON DELETE CASCADE,
            description TEXT,
            unit_price  REAL NOT NULL DEFAULT 0,
            quantity    REAL NOT NULL DEFAULT 1,
            created_at  TEXT DEFAULT (datetime('now', 'localtime'))
        )
    """)

    execute("""
        CREATE TABLE IF NOT EXISTS sf_invoices (
            id               INTEGER PRIMARY KEY AUTOINCREMENT,
            sale_id          INTEGER NOT NULL REFERENCES sf_sales(id),
            invoice_no       TEXT,
            requested_by     INTEGER NOT NULL,
            requested_at     TEXT DEFAULT (datetime('now','localtime')),
            status           TEXT DEFAULT 'pending',
            approved_by      INTEGER,
            approved_at      TEXT,
            rejection_reason TEXT
        )
    """)
    # Migration: drop the UNIQUE constraint on invoice_no so that multiple
    # invoice rows for the same sale can share one invoice number.
    # SQLite does not support DROP CONSTRAINT, so we recreate the table.
    try:
        cols = query("PRAGMA table_info(sf_invoices)")
        col_names = [c['name'] for c in cols] if cols else []
        if col_names:
            # Detect whether the UNIQUE index still exists
            idxs = query("PRAGMA index_list(sf_invoices)")
            unique_on_inv_no = any(
                i['unique'] and
                query(f"PRAGMA index_info({i['name']})")
                and query(f"PRAGMA index_info({i['name']})")[0]['name'] == 'invoice_no'
                for i in (idxs or [])
            )
            if unique_on_inv_no:
                execute("ALTER TABLE sf_invoices RENAME TO sf_invoices_old")
                execute("""
                    CREATE TABLE sf_invoices (
                        id               INTEGER PRIMARY KEY AUTOINCREMENT,
                        sale_id          INTEGER NOT NULL REFERENCES sf_sales(id),
                        invoice_no       TEXT,
                        requested_by     INTEGER NOT NULL,
                        requested_at     TEXT DEFAULT (datetime('now','localtime')),
                        status           TEXT DEFAULT 'pending',
                        approved_by      INTEGER,
                        approved_at      TEXT,
                        rejection_reason TEXT,
                        invoice_type     TEXT DEFAULT 'final',
                        deposit_amount   REAL DEFAULT 0,
                        deposit_pct      REAL DEFAULT 50
                    )
                """)
                execute("""
                    INSERT INTO sf_invoices
                        (id, sale_id, invoice_no, requested_by, requested_at,
                         status, approved_by, approved_at, rejection_reason,
                         invoice_type, deposit_amount, deposit_pct)
                    SELECT id, sale_id, invoice_no, requested_by, requested_at,
                           status, approved_by, approved_at, rejection_reason,
                           COALESCE(invoice_type,'final'),
                           COALESCE(deposit_amount,0),
                           COALESCE(deposit_pct,50)
                    FROM sf_invoices_old
                """)
                execute("DROP TABLE sf_invoices_old")
    except Exception:
        pass  # table not yet created — CREATE TABLE above will handle it
    # Data migration: normalise any sales that already have multiple different
    # invoice numbers — unify them all to the earliest invoice_no for that sale.
    try:
        execute("""
            UPDATE sf_invoices
            SET invoice_no = (
                SELECT invoice_no FROM sf_invoices i2
                WHERE i2.sale_id = sf_invoices.sale_id
                  AND i2.invoice_no IS NOT NULL
                ORDER BY i2.id ASC
                LIMIT 1
            )
            WHERE invoice_no IS NOT NULL
        """)
    except Exception:
        pass
    execute("""
        CREATE TABLE IF NOT EXISTS sf_notifications (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id    INTEGER NOT NULL,
            message    TEXT NOT NULL,
            link       TEXT,
            is_read    INTEGER DEFAULT 0,
            created_at TEXT DEFAULT (datetime('now','localtime'))
        )
    """)
    execute("""
        CREATE TABLE IF NOT EXISTS sf_bank_accounts (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            bank_name    TEXT NOT NULL,
            account_name TEXT,
            account_no   TEXT,
            branch       TEXT,
            is_active    INTEGER NOT NULL DEFAULT 1,
            added_by     INTEGER,
            created_at   TEXT DEFAULT (datetime('now','localtime'))
        )
    """)
    # Seed default statuses — Lead intentionally excluded
    defaults = [
        ("Pending",       "#ffc107", 1),
        ("Quotation",     "#6f42c1", 2),
        ("Confirmed",     "#007bff", 3),
        ("On Design",     "#fd7e14", 4),
        ("On Production", "#20c997", 5),
        ("Fully Paid",    "#28a745", 6),
        ("Finished",      "#343a40", 7),
    ]
    for name, color, order in defaults:
        if not query("SELECT id FROM sf_statuses WHERE name = ?", (name,)):
            execute(
                "INSERT INTO sf_statuses (name, color, order_index, is_system) VALUES (?, ?, ?, 1)",
                (name, color, order)
            )


# ─── Shared helpers ──────────────────────────────────────────────────────────

def _is_manager():
    role = (g.user.get('role_slug') or g.user.get('role_name') or '').lower()
    return 'admin' in role or 'manager' in role


def _access_filter():
    if _is_manager():
        return "1=1", ()
    return "s.assigned_to = ?", (g.user['id'],)


def _get_sale(sale_id):
    where, args = _access_filter()
    rows = query(f"""
        SELECT s.*,
               st.name    AS status_name,  st.color   AS status_color,
               c.name     AS customer_name, c.phone    AS customer_phone,
               c.email    AS customer_email, c.company AS customer_company,
               c.address  AS customer_address,
               u.username AS agent_name,
               COALESCE((SELECT SUM(p.amount) FROM sf_payments p WHERE p.sale_id = s.id),0) AS paid_amount
        FROM sf_sales s
        LEFT JOIN sf_statuses st ON st.id = s.status_id
        LEFT JOIN sf_customers c  ON c.id  = s.customer_id
        LEFT JOIN users        u  ON u.id  = s.assigned_to
        WHERE s.id = ? AND {where}
    """, (sale_id, *args))
    if not rows:
        return None
    sale = dict(rows[0])
    sale['balance'] = sale['total_amount'] - sale['paid_amount']
    return sale


def _generate_ref(sale_id: int) -> str:
    return f"SALE-{sale_id:04d}"


def _notify(user_id, message, link=None):
    """Create an in-app notification for a user."""
    try:
        execute("INSERT INTO sf_notifications (user_id, message, link) VALUES (?,?,?)",
                (user_id, message, link))
    except Exception:
        pass


def _sf_unread(user_id):
    """Count unread notifications for a user."""
    try:
        r = query("SELECT COUNT(*) AS cnt FROM sf_notifications WHERE user_id=? AND is_read=0", (user_id,))
        return r[0]['cnt'] if r else 0
    except Exception:
        return 0


def _notify_admins(message, link=None):
    """Send notification to all admin-role users."""
    try:
        admins = query("""
            SELECT u.id FROM users u
            JOIN roles r ON r.id = u.role_id
            WHERE r.slug IN ('super_admin','admin')
        """)
        for a in admins:
            _notify(a['id'], message, link)
    except Exception:
        pass


def _get_full_sale(sale_id):
    """Fetch sale without agent-visibility restriction (for invoice generation)."""
    rows = query("""
        SELECT s.*,
               st.name  AS status_name,  st.color   AS status_color,
               c.name   AS customer_name, c.phone    AS customer_phone,
               c.email  AS customer_email, c.company AS customer_company,
               c.address AS customer_address,
               u.username AS agent_name,
               COALESCE((SELECT SUM(p.amount) FROM sf_payments p WHERE p.sale_id=s.id),0) AS paid_amount
        FROM sf_sales s
        LEFT JOIN sf_statuses st ON st.id=s.status_id
        LEFT JOIN sf_customers c  ON c.id=s.customer_id
        LEFT JOIN users        u  ON u.id=s.assigned_to
        WHERE s.id=?
    """, (sale_id,))
    if not rows:
        return None
    sale = dict(rows[0])
    sale['balance'] = sale['total_amount'] - sale['paid_amount']
    return sale


def _save_prod_image(file_obj, module_no, sale_id):
    """Save uploaded production image; return filename or None."""
    if not file_obj or not file_obj.filename:
        return None
    ext = file_obj.filename.rsplit('.', 1)[-1].lower()
    if ext not in ALLOWED_IMG_EXT:
        return None
    base     = secure_filename(module_no) if module_no else f'sale_{sale_id}'
    filename = f'{base}.{ext}'
    save_dir = os.path.join(current_app.root_path, PROD_IMG_FOLDER)
    os.makedirs(save_dir, exist_ok=True)
    file_obj.save(os.path.join(save_dir, filename))
    return filename


def _parse_charges(form):
    """
    Extract additional charge rows from a multidict form.
    Returns list of (description, unit_price, quantity, amount) tuples
    and total charges value.
    """
    descs  = form.getlist('charges_desc[]')
    prices = form.getlist('charges_price[]')
    qtys   = form.getlist('charges_qty[]')
    rows, total = [], 0.0
    for i in range(max(len(descs), len(prices), 0)):
        desc  = descs[i].strip()  if i < len(descs)  else ''
        price = float(prices[i])  if i < len(prices) and prices[i].strip() else 0.0
        qty   = float(qtys[i])    if i < len(qtys)   and qtys[i].strip()   else 1.0
        if desc or price > 0:
            amt = round(price * qty, 2)
            rows.append((desc, price, qty, amt))
            total += amt
    return rows, round(total, 2)


def _calc_total(form):
    """
    Parse pricing fields from a form dict and return
    (unit_price, quantity, discount, discount_type, discount_amount, total, errors).

    Discount input supports two formats:
      "10%"  or  "10 %"  → percentage of subtotal
      "5000"             → fixed currency amount
    """
    errors = []
    try:
        unit_price = float(form.get('unit_price') or 0)
        quantity   = float(form.get('quantity')   or 1)
    except ValueError:
        errors.append("Unit price and quantity must be valid numbers.")
        return 0, 1, 0, 'percent', 0, 0, errors

    # Parse discount — honour "%" suffix typed by the user
    raw_disc = (form.get('discount') or '').strip()
    if raw_disc.endswith('%'):
        discount_type  = 'percent'
        discount       = float(raw_disc.rstrip('%').strip() or 0)
    else:
        # Also respect the hidden discount_type field (set by the JS toggle)
        discount_type  = form.get('discount_type', 'percent')
        discount       = float(raw_disc or 0)

    discount = max(0, discount)

    if unit_price > 0 and quantity > 0:
        subtotal = unit_price * quantity
        if discount_type == 'percent':
            discount_amount = subtotal * min(discount, 100) / 100
        else:
            discount_amount = min(discount, subtotal)
        total = round(subtotal - discount_amount, 2)
    else:
        # Fall back to manually entered total
        try:
            total = float(form.get('total_amount') or 0)
        except ValueError:
            errors.append("Total amount must be a valid number.")
            total = 0
        subtotal = total
        discount_amount = 0

    if total < 0:
        errors.append("Total amount cannot be negative.")

    return unit_price, quantity, discount, discount_type, discount_amount, total, errors


# ════════════════════════════════════════════════════════════════════════════
# SALES LIST
# ════════════════════════════════════════════════════════════════════════════

@blueprint.route("/")
@_sf_require("view")
def index():
    where, base_args = _access_filter()
    status_filter = request.args.get('status', '').strip()
    search        = request.args.get('q',      '').strip()
    conditions, args = [where], list(base_args)
    # Exclude "Finished" sales from the main pipeline view
    conditions.append("(s.status_id IS NULL OR s.status_id NOT IN "
                      "(SELECT id FROM sf_statuses WHERE name='Finished'))")
    if status_filter:
        conditions.append("s.status_id = ?"); args.append(status_filter)
    if search:
        conditions.append("(s.name LIKE ? OR s.sale_ref LIKE ? OR c.name LIKE ? OR c.company LIKE ?)")
        args += [f'%{search}%'] * 4
    wc = " AND ".join(conditions)
    raw = query(f"""
        SELECT s.*, st.name AS status_name, st.color AS status_color,
               c.name AS customer_name, c.company AS customer_company,
               u.username AS agent_name,
               COALESCE((SELECT SUM(p.amount) FROM sf_payments p WHERE p.sale_id=s.id),0) AS paid_amount
        FROM sf_sales s
        LEFT JOIN sf_statuses st ON st.id=s.status_id
        LEFT JOIN sf_customers c  ON c.id=s.customer_id
        LEFT JOIN users        u  ON u.id=s.assigned_to
        WHERE {wc} ORDER BY s.created_at DESC
    """, args)
    sales = [dict(s) | {'balance': s['total_amount'] - s['paid_amount']} for s in raw]
    statuses = query("SELECT * FROM sf_statuses ORDER BY order_index")
    stats = {'count': len(sales),
             'amount':  sum(s['total_amount'] for s in sales),
             'paid':    sum(s['paid_amount']  for s in sales),
             'balance': sum(s['balance']      for s in sales)}
    return render_template("modules/sales_force/index.html",
                           sales=sales, statuses=statuses,
                           status_filter=status_filter, search=search,
                           is_manager=_is_manager(), currency=CURRENCY, stats=stats,
                           unread=_sf_unread(g.user['id']))


# ════════════════════════════════════════════════════════════════════════════
# CUSTOMERS
# ════════════════════════════════════════════════════════════════════════════

@blueprint.route("/customers/")
@_sf_require("view")
def customers():
    search = request.args.get('q', '').strip()
    base   = """SELECT c.*, u.username AS created_by_name,
                       (SELECT COUNT(*) FROM sf_sales s WHERE s.customer_id=c.id) AS sale_count
                FROM sf_customers c LEFT JOIN users u ON u.id=c.created_by"""
    rows = (query(base + " WHERE c.name LIKE ? OR c.phone LIKE ? OR c.email LIKE ? OR c.company LIKE ? ORDER BY c.name",
                  [f'%{search}%']*4) if search else query(base + " ORDER BY c.name"))
    return render_template("modules/sales_force/customers.html", customers=rows, search=search)


@blueprint.route("/customers/search")
@_sf_require("view")
def customer_search():
    q = request.args.get('q', '').strip()
    if len(q) < 1:
        return jsonify([])
    rows = query("SELECT id,name,phone,email,company FROM sf_customers "
                 "WHERE name LIKE ? OR phone LIKE ? OR email LIKE ? OR company LIKE ? ORDER BY name LIMIT 10",
                 [f'%{q}%']*4)
    return jsonify([dict(r) for r in rows])


@blueprint.route("/customers/add", methods=["GET","POST"])
@_sf_require("create")
def customer_add():
    if request.method == "POST":
        name = request.form.get('name','').strip()
        if not name:
            flash("Customer name is required.", "danger")
            return render_template("modules/sales_force/customer_form.html", form=request.form, action="add")
        execute("INSERT INTO sf_customers (name,phone,email,company,address,notes,created_by) VALUES(?,?,?,?,?,?,?)",
                (name, request.form.get('phone','').strip(), request.form.get('email','').strip(),
                 request.form.get('company','').strip(), request.form.get('address','').strip(),
                 request.form.get('notes','').strip(), g.user['id']))
        flash(f"Customer '{name}' added.", "success")
        return redirect(request.args.get('next') or url_for("sales_force.customers"))
    return render_template("modules/sales_force/customer_form.html", form={}, action="add")


@blueprint.route("/customers/<int:cid>/edit", methods=["GET","POST"])
@_sf_require("edit")
def customer_edit(cid):
    rows = query("SELECT * FROM sf_customers WHERE id=?", (cid,))
    if not rows: abort(404)
    customer = rows[0]
    if request.method == "POST":
        name = request.form.get('name','').strip()
        if not name:
            flash("Customer name is required.", "danger")
            return render_template("modules/sales_force/customer_form.html",
                                   form=request.form, customer=customer, action="edit")
        execute("UPDATE sf_customers SET name=?,phone=?,email=?,company=?,address=?,notes=? WHERE id=?",
                (name, request.form.get('phone','').strip(), request.form.get('email','').strip(),
                 request.form.get('company','').strip(), request.form.get('address','').strip(),
                 request.form.get('notes','').strip(), cid))
        flash(f"Customer '{name}' updated.", "success")
        return redirect(url_for("sales_force.customers"))
    return render_template("modules/sales_force/customer_form.html",
                           form=dict(customer), customer=customer, action="edit")


# ════════════════════════════════════════════════════════════════════════════
# SALES CRUD
# ════════════════════════════════════════════════════════════════════════════

@blueprint.route("/sales/add", methods=["GET","POST"])
@_sf_require("create")
def sale_add():
    statuses = query("SELECT * FROM sf_statuses ORDER BY order_index")
    if request.method == "POST":
        name        = request.form.get('name','').strip()
        desc        = request.form.get('description','').strip()
        item_type   = request.form.get('item_type','').strip()
        customer_id = request.form.get('customer_id') or None
        status_id   = request.form.get('status_id')   or None
        prod_no     = request.form.get('production_module_no','').strip()
        errors = []
        if not name:        errors.append("Sale name is required.")
        if not customer_id: errors.append("Please select a customer.")
        unit_price, quantity, discount, discount_type, _, base_total, calc_errors = _calc_total(request.form)
        errors += calc_errors
        charge_rows, charges_total = _parse_charges(request.form)
        grand_total = round(base_total + charges_total, 2)
        if errors:
            for e in errors: flash(e, "danger")
            return render_template("modules/sales_force/sale_form.html",
                                   form=request.form, statuses=statuses, currency=CURRENCY, action="add")
        sid = execute("""INSERT INTO sf_sales
                         (name,description,total_amount,status_id,customer_id,
                          item_type,unit_price,quantity,discount,discount_type,
                          production_module_no,assigned_to,created_by)
                         VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                      (name, desc, grand_total, status_id, customer_id,
                       item_type or None, unit_price, quantity, discount, discount_type,
                       prod_no or None, g.user['id'], g.user['id']))
        ref = _generate_ref(sid)
        execute("UPDATE sf_sales SET sale_ref=? WHERE id=?", (ref, sid))
        # Save additional charges
        for cdesc, cprice, cqty, _ in charge_rows:
            execute("INSERT INTO sf_additional_charges (sale_id,description,unit_price,quantity) VALUES(?,?,?,?)",
                    (sid, cdesc, cprice, cqty))
        # Save production image
        img_file = request.files.get('production_image')
        img_name = _save_prod_image(img_file, prod_no, sid)
        if img_name:
            execute("UPDATE sf_sales SET production_image=? WHERE id=?", (img_name, sid))
        flash(f"Sale {ref} created.", "success")
        # Auto-request deposit (proforma) invoice if checkbox was ticked
        if request.form.get('auto_deposit_invoice'):
            new_sale = _get_full_sale(sid)
            if new_sale:
                try:
                    dep_pct = float(request.form.get('deposit_pct', 50))
                except (ValueError, TypeError):
                    dep_pct = 50
                dep_pct = max(1.0, min(100.0, dep_pct))
                try:
                    _, inv_no = _make_invoice(new_sale, 'proforma', g.user['id'], dep_pct)
                    flash(f"Deposit invoice {inv_no} ({dep_pct:g}%) requested — awaiting admin approval.", "info")
                except ValueError as e:
                    flash(str(e), "warning")
        return redirect(url_for("sales_force.sale_detail", sale_id=sid))
    preselect_customer = None
    if cid := request.args.get('customer_id'):
        r = query("SELECT id,name,phone,company FROM sf_customers WHERE id=?", (cid,))
        if r: preselect_customer = dict(r[0])
    return render_template("modules/sales_force/sale_form.html",
                           form={}, statuses=statuses, currency=CURRENCY,
                           action="add", preselect_customer=preselect_customer,
                           existing_charges=[])


@blueprint.route("/sales/<int:sale_id>/")
@_sf_require("view")
def sale_detail(sale_id):
    sale = _get_sale(sale_id)
    if not sale: abort(404)
    payments = query("SELECT p.*, u.username AS recorded_by_name FROM sf_payments p LEFT JOIN users u ON u.id=p.recorded_by WHERE p.sale_id=? ORDER BY p.payment_date DESC, p.id DESC", (sale_id,))
    notes    = query("SELECT n.*, u.username AS author FROM sf_sale_notes n LEFT JOIN users u ON u.id=n.created_by WHERE n.sale_id=? ORDER BY n.created_at DESC", (sale_id,))
    charges  = query("SELECT * FROM sf_additional_charges WHERE sale_id=? ORDER BY id", (sale_id,))
    statuses = query("SELECT * FROM sf_statuses ORDER BY order_index")
    sale_invoices = query("SELECT i.*, u.username AS approved_by_name, r.username AS req_name FROM sf_invoices i LEFT JOIN users u ON u.id=i.approved_by LEFT JOIN users r ON r.id=i.requested_by WHERE i.sale_id=? ORDER BY i.id DESC", (sale_id,))
    sale_invoices   = [dict(i) for i in sale_invoices]
    bank_accounts   = query("SELECT * FROM sf_bank_accounts WHERE is_active=1 ORDER BY bank_name")
    return render_template("modules/sales_force/sale_detail.html",
                           sale=sale, payments=payments, notes=notes, charges=charges,
                           statuses=statuses, currency=CURRENCY, is_manager=_is_manager(),
                           today=datetime.now().strftime('%Y-%m-%d'),
                           sale_invoices=sale_invoices, bank_accounts=bank_accounts,
                           unread=_sf_unread(g.user['id']))


@blueprint.route("/sales/<int:sale_id>/edit", methods=["GET","POST"])
@_sf_require("edit")
def sale_edit(sale_id):
    sale = _get_sale(sale_id)
    if not sale: abort(404)
    statuses = query("SELECT * FROM sf_statuses ORDER BY order_index")
    existing_charges = query("SELECT * FROM sf_additional_charges WHERE sale_id=? ORDER BY id", (sale_id,))
    if request.method == "POST":
        name        = request.form.get('name','').strip()
        customer_id = request.form.get('customer_id') or None
        status_id   = request.form.get('status_id')   or None
        item_type   = request.form.get('item_type','').strip()
        prod_no     = request.form.get('production_module_no','').strip()
        errors = []
        if not name:        errors.append("Sale name is required.")
        if not customer_id: errors.append("Please select a customer.")
        unit_price, quantity, discount, discount_type, _, base_total, calc_errors = _calc_total(request.form)
        errors += calc_errors
        charge_rows, charges_total = _parse_charges(request.form)
        grand_total = round(base_total + charges_total, 2)
        if errors:
            for e in errors: flash(e, "danger")
            return render_template("modules/sales_force/sale_form.html",
                                   form=request.form, sale=sale, statuses=statuses,
                                   currency=CURRENCY, action="edit",
                                   existing_charges=existing_charges)
        # Handle image upload (keep existing if no new file)
        img_file    = request.files.get('production_image')
        img_name    = _save_prod_image(img_file, prod_no or str(sale_id), sale_id)
        current_img = img_name if img_name else sale.get('production_image')
        execute("""UPDATE sf_sales
                   SET name=?,description=?,total_amount=?,status_id=?,customer_id=?,
                       item_type=?,unit_price=?,quantity=?,discount=?,discount_type=?,
                       production_module_no=?,production_image=?,
                       updated_at=datetime('now','localtime')
                   WHERE id=?""",
                (name, request.form.get('description','').strip(), grand_total, status_id, customer_id,
                 item_type or None, unit_price, quantity, discount, discount_type,
                 prod_no or None, current_img, sale_id))
        # Rebuild additional charges
        execute("DELETE FROM sf_additional_charges WHERE sale_id=?", (sale_id,))
        for cdesc, cprice, cqty, _ in charge_rows:
            execute("INSERT INTO sf_additional_charges (sale_id,description,unit_price,quantity) VALUES(?,?,?,?)",
                    (sale_id, cdesc, cprice, cqty))
        flash("Sale updated.", "success")
        return redirect(url_for("sales_force.sale_detail", sale_id=sale_id))
    return render_template("modules/sales_force/sale_form.html",
                           form=sale, sale=sale, statuses=statuses, currency=CURRENCY,
                           action="edit", existing_charges=existing_charges)


@blueprint.route("/sales/<int:sale_id>/status", methods=["POST"])
@_sf_require("edit")
def sale_status_update(sale_id):
    sale = _get_sale(sale_id)
    if not sale: abort(404)
    execute("UPDATE sf_sales SET status_id=?, updated_at=datetime('now','localtime') WHERE id=?",
            (request.form.get('status_id') or None, sale_id))
    flash("Status updated.", "success")
    return redirect(url_for("sales_force.sale_detail", sale_id=sale_id))


# ════════════════════════════════════════════════════════════════════════════
# PAYMENTS
# ════════════════════════════════════════════════════════════════════════════

@blueprint.route("/sales/<int:sale_id>/payment/add", methods=["POST"])
@_sf_require("edit")
def payment_add(sale_id):
    sale = _get_sale(sale_id)
    if not sale: abort(404)
    try:
        amount = float(request.form.get("amount","0"))
        if amount <= 0: raise ValueError
    except ValueError:
        flash("Enter a valid amount greater than zero.", "danger")
        return redirect(url_for("sales_force.sale_detail", sale_id=sale_id))
    pdate = request.form.get("payment_date","").strip()
    if not pdate:
        flash("Payment date is required.", "danger")
        return redirect(url_for("sales_force.sale_detail", sale_id=sale_id))

    method         = request.form.get("payment_method", "cash")
    if method not in ("cash", "bank_transfer", "cheque"): method = "cash"
    bank_account_id = request.form.get("bank_account_id") or None
    cheque_no       = request.form.get("cheque_no","").strip() or None
    reference       = request.form.get("reference","").strip() or None
    notes_val       = request.form.get("notes","").strip() or None

    # Validation
    if method == "bank_transfer" and not bank_account_id:
        flash("Please select a bank account for bank transfer.", "danger")
        return redirect(url_for("sales_force.sale_detail", sale_id=sale_id))
    if method == "cheque" and not cheque_no:
        flash("Cheque number is required.", "danger")
        return redirect(url_for("sales_force.sale_detail", sale_id=sale_id))

    execute("INSERT INTO sf_payments "
            "(sale_id,amount,payment_date,reference,notes,recorded_by,payment_method,bank_account_id,cheque_no) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (sale_id, amount, pdate, reference, notes_val,
             g.user["id"], method, bank_account_id, cheque_no))

    updated = _get_sale(sale_id)
    if updated and updated["balance"] <= 0:
        fp = query("SELECT id FROM sf_statuses WHERE name='Fully Paid'")
        if fp:
            execute("UPDATE sf_sales SET status_id=?,updated_at=datetime('now','localtime') WHERE id=?",
                    (fp[0]["id"], sale_id))
        flash(f"Payment of {CURRENCY} {amount:,.2f} recorded. Sale is now Fully Paid! 🎉", "success")
    else:
        method_label = {"cash":"Cash","bank_transfer":"Bank Transfer","cheque":"Cheque"}.get(method, method)
        flash(f"Payment of {CURRENCY} {amount:,.2f} ({method_label}) recorded.", "success")
    return redirect(url_for("sales_force.sale_detail", sale_id=sale_id))


@blueprint.route("/sales/<int:sale_id>/payment/<int:pid>/delete", methods=["POST"])
@_sf_require("delete")
def payment_delete(sale_id, pid):
    if not _get_sale(sale_id): abort(404)
    execute("DELETE FROM sf_payments WHERE id=? AND sale_id=?", (pid, sale_id))
    flash("Payment removed.", "warning")
    return redirect(url_for("sales_force.sale_detail", sale_id=sale_id))


# ════════════════════════════════════════════════════════════════════════════
# SALE NOTES
# ════════════════════════════════════════════════════════════════════════════

@blueprint.route("/sales/<int:sale_id>/note/add", methods=["POST"])
@_sf_require("edit")
def note_add(sale_id):
    if not _get_sale(sale_id): abort(404)
    note = request.form.get('note','').strip()
    if not note:
        flash("Note cannot be empty.", "danger")
        return redirect(url_for("sales_force.sale_detail", sale_id=sale_id))
    execute("INSERT INTO sf_sale_notes (sale_id,note,created_by) VALUES(?,?,?)",
            (sale_id, note, g.user['id']))
    flash("Note added.", "success")
    return redirect(url_for("sales_force.sale_detail", sale_id=sale_id))


# ════════════════════════════════════════════════════════════════════════════
# LEADERBOARD
# ════════════════════════════════════════════════════════════════════════════

def _is_lb_admin():
    """True for super_admin or admin — can manage leaderboard members."""
    role = (g.user.get('role_slug') or g.user.get('role_name') or '').lower()
    return 'admin' in role


@blueprint.route("/leaderboard")
@_sf_require("view")
def leaderboard():
    import json as _json

    now       = datetime.now()
    sel_year  = request.args.get('year',  str(now.year))
    sel_month = request.args.get('month', f"{now.month:02d}")
    pers_year = request.args.get('py',    str(now.year))
    month_str = f"{sel_year}-{int(sel_month):02d}"
    years     = list(range(now.year - 3, now.year + 1))

    # ── Leaderboard: total quantity per registered executive for selected month
    members = query("""
        SELECT u.id, u.username,
               COALESCE(SUM(
                   CASE WHEN strftime('%Y-%m', s.created_at) = ? THEN s.quantity ELSE 0 END
               ), 0) AS total_qty,
               COUNT(
                   CASE WHEN strftime('%Y-%m', s.created_at) = ? THEN 1 END
               ) AS total_orders
        FROM sf_leaderboard_members lm
        JOIN  users    u ON u.id = lm.user_id
        LEFT JOIN sf_sales s ON s.assigned_to = u.id
        GROUP BY u.id, u.username
        ORDER BY total_qty DESC
    """, (month_str, month_str))

    lb_labels = _json.dumps([m['username']           for m in members])
    lb_qty    = _json.dumps([float(m['total_qty'] or 0)  for m in members])
    lb_orders = _json.dumps([int(m['total_orders'] or 0) for m in members])

    # ── Personal: monthly totals for logged-in user in selected year
    pers_rows = query("""
        SELECT CAST(strftime('%m', created_at) AS INTEGER) AS month,
               COALESCE(SUM(quantity), 0) AS total_qty,
               COUNT(*) AS total_orders
        FROM sf_sales
        WHERE assigned_to = ? AND strftime('%Y', created_at) = ?
        GROUP BY month ORDER BY month
    """, (g.user['id'], pers_year))

    pers_qty    = [0.0] * 12
    pers_orders_m = [0]  * 12
    for row in pers_rows:
        idx = int(row['month']) - 1
        pers_qty[idx]      = float(row['total_qty']    or 0)
        pers_orders_m[idx] = int(row['total_orders'] or 0)

    # ── Available users to add (admin only)
    available_users = []
    if _is_lb_admin():
        available_users = query("""
            SELECT id, username FROM users
            WHERE id NOT IN (SELECT user_id FROM sf_leaderboard_members)
            ORDER BY username
        """)

    return render_template("modules/sales_force/leaderboard.html",
        members=members,
        lb_labels=lb_labels, lb_qty=lb_qty, lb_orders=lb_orders,
        pers_qty=_json.dumps(pers_qty),
        pers_orders=_json.dumps(pers_orders_m),
        sel_year=sel_year, sel_month=sel_month,
        pers_year=pers_year, years=years,
        month_str=month_str,
        is_lb_admin=_is_lb_admin(),
        available_users=available_users,
        currency=CURRENCY,
        is_manager=_is_manager(),
    )


@blueprint.route("/leaderboard/members/add", methods=["POST"])
@_sf_require("admin")
def leaderboard_member_add():
    user_id = request.form.get('user_id', '').strip()
    if not user_id:
        flash("Please select a user.", "danger")
        return redirect(url_for("sales_force.leaderboard"))
    if query("SELECT id FROM sf_leaderboard_members WHERE user_id=?", (user_id,)):
        flash("That user is already on the leaderboard.", "warning")
        return redirect(url_for("sales_force.leaderboard"))
    execute("INSERT INTO sf_leaderboard_members (user_id, added_by) VALUES (?,?)",
            (user_id, g.user['id']))
    flash("Executive added to leaderboard.", "success")
    return redirect(url_for("sales_force.leaderboard"))


@blueprint.route("/leaderboard/members/<int:uid>/remove", methods=["POST"])
@_sf_require("admin")
def leaderboard_member_remove(uid):
    execute("DELETE FROM sf_leaderboard_members WHERE user_id=?", (uid,))
    flash("Executive removed from leaderboard.", "warning")
    return redirect(url_for("sales_force.leaderboard"))


# ════════════════════════════════════════════════════════════════════════════
# PRODUCTION IMAGE
# ════════════════════════════════════════════════════════════════════════════

@blueprint.route("/production-image/<path:filename>")
@_sf_require("view")
def production_image(filename):
    img_dir = os.path.join(current_app.root_path, PROD_IMG_FOLDER)
    return send_from_directory(img_dir, filename)


# ════════════════════════════════════════════════════════════════════════════
# FINISHED SALES
# ════════════════════════════════════════════════════════════════════════════

@blueprint.route("/finished")
@_sf_require("view")
def finished_sales():
    where, base_args = _access_filter()
    search = request.args.get('q', '').strip()
    conditions = [where,
                  "s.status_id IN (SELECT id FROM sf_statuses WHERE name='Finished')"]
    args = list(base_args)
    if search:
        conditions.append("(s.name LIKE ? OR s.sale_ref LIKE ? OR c.name LIKE ?)")
        args += [f'%{search}%'] * 3
    wc = " AND ".join(conditions)
    raw = query(f"""
        SELECT s.*, st.name AS status_name, st.color AS status_color,
               c.name AS customer_name, c.company AS customer_company,
               u.username AS agent_name,
               COALESCE((SELECT SUM(p.amount) FROM sf_payments p WHERE p.sale_id=s.id),0) AS paid_amount
        FROM sf_sales s
        LEFT JOIN sf_statuses st ON st.id=s.status_id
        LEFT JOIN sf_customers c  ON c.id=s.customer_id
        LEFT JOIN users        u  ON u.id=s.assigned_to
        WHERE {wc} ORDER BY s.updated_at DESC
    """, args)
    sales = [dict(s) | {'balance': s['total_amount'] - s['paid_amount']} for s in raw]
    return render_template("modules/sales_force/finished_sales.html",
                           sales=sales, search=search,
                           is_manager=_is_manager(), currency=CURRENCY,
                           unread=_sf_unread(g.user['id']))


# ════════════════════════════════════════════════════════════════════════════
# INVOICES
# ════════════════════════════════════════════════════════════════════════════

@blueprint.route("/invoices")
@_sf_require("view")
def invoices():
    q          = request.args.get("q",         "").strip()
    from_date  = request.args.get("from_date", "").strip()
    to_date    = request.args.get("to_date",   "").strip()
    status_f   = request.args.get("status",    "").strip()

    conditions = []
    params     = []
    if not _is_manager():
        conditions.append("i.requested_by=?")
        params.append(g.user["id"])
    if q:
        conditions.append("(i.invoice_no LIKE ? OR s.sale_ref LIKE ? OR s.name LIKE ? OR c.name LIKE ? OR u.username LIKE ?)")
        params += [f"%{q}%"] * 5
    if from_date:
        conditions.append("DATE(i.requested_at) >= ?")
        params.append(from_date)
    if to_date:
        conditions.append("DATE(i.requested_at) <= ?")
        params.append(to_date)
    if status_f:
        conditions.append("i.status = ?")
        params.append(status_f)

    where = ("WHERE " + " AND ".join(conditions)) if conditions else ""
    inv_list = query(f"""
        SELECT i.*, s.sale_ref, s.name AS sale_name,
               c.name AS customer_name,
               u.username AS requested_by_name,
               a.username AS approved_by_name
        FROM sf_invoices i
        JOIN  sf_sales s  ON s.id=i.sale_id
        LEFT JOIN sf_customers c ON c.id=s.customer_id
        LEFT JOIN users u ON u.id=i.requested_by
        LEFT JOIN users a ON a.id=i.approved_by
        {where}
        ORDER BY i.requested_at DESC
    """, params)
    execute("UPDATE sf_notifications SET is_read=1 WHERE user_id=? AND (link LIKE '%/invoices%')",
            (g.user["id"],))
    return render_template("modules/sales_force/invoices.html",
                           invoices=inv_list, is_manager=_is_manager(),
                           q=q, from_date=from_date, to_date=to_date, status_f=status_f,
                           unread=_sf_unread(g.user["id"]))


def _invoice_exists(sale_id, invoice_type):
    """
    Return the existing invoice row if an active (non-rejected) invoice of
    this type already exists for the sale, otherwise None.
    """
    rows = query(
        "SELECT * FROM sf_invoices WHERE sale_id=? AND invoice_type=? AND status != 'rejected'",
        (sale_id, invoice_type)
    )
    return dict(rows[0]) if rows else None


def _make_invoice(sale, invoice_type, requested_by, deposit_pct=50):
    """
    Create an invoice record and notify admins.
    invoice_type : "final"    -> full total amount
                   "proforma" -> deposit_pct % of total
    deposit_pct  : 1-100, default 50

    One invoice number per sale — all invoice types for the same sale share
    the same invoice_no (derived from the sale_ref on first creation,
    e.g. INV-SALE-0012).  Subsequent invoices on the same sale reuse it.
    Returns (inv_id, inv_no), or raises ValueError if a non-rejected
    invoice of this type already exists for the sale.
    """
    # Guard: one active invoice per type per sale
    existing = _invoice_exists(sale["id"], invoice_type)
    if existing:
        raise ValueError(
            f"An active {invoice_type} invoice ({existing['invoice_no']}) already exists "
            f"for this sale."
        )

    deposit_pct    = max(1.0, min(100.0, float(deposit_pct)))
    total          = sale["total_amount"] or 0
    deposit_amount = round(total * deposit_pct / 100, 2) if invoice_type == "proforma" else total

    # Reuse the invoice number already assigned to this sale (if any),
    # otherwise derive a new one from the sale_ref so every invoice for
    # the same sale shares a single number (e.g. INV-SALE-0012).
    prior = query(
        "SELECT invoice_no FROM sf_invoices WHERE sale_id=? AND invoice_no IS NOT NULL LIMIT 1",
        (sale["id"],)
    )
    if prior:
        inv_no = prior[0]["invoice_no"]
    else:
        sale_ref = sale.get("sale_ref") or f"SALE-{sale['id']:04d}"
        inv_no   = f"INV-{sale_ref}"

    inv_id = execute(
        "INSERT INTO sf_invoices (sale_id, requested_by, invoice_type, deposit_amount, deposit_pct, invoice_no) "
        "VALUES (?,?,?,?,?,?)",
        (sale["id"], requested_by, invoice_type, deposit_amount, deposit_pct, inv_no)
    )

    pct_str    = f"{deposit_pct:g}%"
    type_label = f"Deposit ({pct_str})" if invoice_type == "proforma" else "Final"
    _notify_admins(
        f"[{type_label}] Invoice {inv_no} requested by "
        f"{g.user.get('username','?')} for sale {sale['sale_ref']}.",
        url_for("sales_force.invoices")
    )
    return inv_id, inv_no


@blueprint.route("/sales/<int:sale_id>/invoice/request", methods=["POST"])
@_sf_require("create")
def invoice_request(sale_id):
    sale = _get_full_sale(sale_id)
    if not sale:
        abort(404)
    invoice_type = request.form.get('invoice_type', 'final')
    if invoice_type not in ('final', 'proforma'):
        invoice_type = 'final'
    try:
        deposit_pct = float(request.form.get('deposit_pct', 50))
    except (ValueError, TypeError):
        deposit_pct = 50
    deposit_pct = max(1.0, min(100.0, deposit_pct))
    try:
        _, inv_no = _make_invoice(sale, invoice_type, g.user['id'], deposit_pct)
    except ValueError as e:
        flash(str(e), "warning")
        return redirect(url_for("sales_force.sale_detail", sale_id=sale_id))
    pct_str = f"{deposit_pct:g}%"
    label = f"Deposit ({pct_str}) invoice" if invoice_type == 'proforma' else "Invoice"
    flash(f"{label} {inv_no} requested — awaiting admin approval.", "success")
    return redirect(url_for("sales_force.sale_detail", sale_id=sale_id))


@blueprint.route("/invoices/<int:inv_id>/view")
@_sf_require("view")
def invoice_view(inv_id):
    inv = query("SELECT * FROM sf_invoices WHERE id=?", (inv_id,))
    if not inv:
        abort(404)
    inv = dict(inv[0])
    if not _is_manager() and inv['requested_by'] != g.user['id']:
        abort(403)
    if not _is_manager() and inv['status'] != 'approved':
        flash("This invoice has not been approved yet.", "warning")
        return redirect(url_for("sales_force.invoices"))
    sale    = _get_full_sale(inv['sale_id'])
    charges = query("SELECT * FROM sf_additional_charges WHERE sale_id=? ORDER BY id", (inv['sale_id'],))
    payments= query("SELECT * FROM sf_payments WHERE sale_id=? ORDER BY payment_date", (inv['sale_id'],))
    return render_template("modules/sales_force/invoice_print.html",
                           invoice=inv, sale=sale, charges=charges,
                           payments=payments, currency=CURRENCY)


@blueprint.route("/invoices/<int:inv_id>/approve", methods=["POST"])
@_sf_require("edit")
def invoice_approve(inv_id):
    inv = query("SELECT * FROM sf_invoices WHERE id=?", (inv_id,))
    if not inv:
        abort(404)
    inv = dict(inv[0])
    execute("""UPDATE sf_invoices
               SET status='approved', approved_by=?, approved_at=datetime('now','localtime')
               WHERE id=?""", (g.user['id'], inv_id))
    _notify(inv['requested_by'],
            f"✅ Invoice {inv['invoice_no']} approved — you can now download it.",
            url_for("sales_force.invoice_view", inv_id=inv_id))
    flash(f"Invoice {inv['invoice_no']} approved.", "success")
    return redirect(url_for("sales_force.invoices"))


@blueprint.route("/invoices/<int:inv_id>/reject", methods=["POST"])
@_sf_require("edit")
def invoice_reject(inv_id):
    inv = query("SELECT * FROM sf_invoices WHERE id=?", (inv_id,))
    if not inv:
        abort(404)
    inv    = dict(inv[0])
    reason = request.form.get('reason', '').strip()
    execute("""UPDATE sf_invoices
               SET status='rejected', approved_by=?, approved_at=datetime('now','localtime'),
                   rejection_reason=?
               WHERE id=?""", (g.user['id'], reason or None, inv_id))
    msg = f"❌ Invoice {inv['invoice_no']} was rejected."
    if reason:
        msg += f" Reason: {reason}"
    _notify(inv['requested_by'], msg, url_for("sales_force.invoices"))
    flash(f"Invoice {inv['invoice_no']} rejected.", "warning")
    return redirect(url_for("sales_force.invoices"))



@blueprint.route("/invoices/<int:inv_id>/delete", methods=["POST"])
@_sf_require("delete")
def invoice_delete(inv_id):
    inv = query("SELECT * FROM sf_invoices WHERE id=?", (inv_id,))
    if not inv:
        abort(404)
    inv = dict(inv[0])
    execute("DELETE FROM sf_invoices WHERE id=?", (inv_id,))
    flash(f"Invoice {inv['invoice_no']} has been permanently deleted.", "warning")
    # Determine where to redirect — sale detail if referrer contains sale_id
    return_to = request.form.get('return_to', '')
    if return_to == 'sale' and inv.get('sale_id'):
        return redirect(url_for("sales_force.sale_detail", sale_id=inv['sale_id']))
    return redirect(url_for("sales_force.invoices"))


# ════════════════════════════════════════════════════════════════════════════
# ADMIN — BANK ACCOUNTS
# ════════════════════════════════════════════════════════════════════════════

@blueprint.route("/admin/banks")
@_sf_require("admin")
def admin_banks():
    banks = query("SELECT * FROM sf_bank_accounts ORDER BY bank_name")
    return render_template("modules/sales_force/admin_banks.html",
                           banks=banks, unread=_sf_unread(g.user['id']))


@blueprint.route("/admin/banks/add", methods=["POST"])
@_sf_require("admin")
def bank_add():
    bank_name    = request.form.get('bank_name',    '').strip()
    account_name = request.form.get('account_name', '').strip()
    account_no   = request.form.get('account_no',   '').strip()
    branch       = request.form.get('branch',       '').strip()
    if not bank_name:
        flash("Bank name is required.", "danger")
        return redirect(url_for("sales_force.admin_banks"))
    execute("INSERT INTO sf_bank_accounts (bank_name,account_name,account_no,branch,added_by) VALUES(?,?,?,?,?)",
            (bank_name, account_name or None, account_no or None, branch or None, g.user['id']))
    flash(f"Bank account '{bank_name}' added.", "success")
    return redirect(url_for("sales_force.admin_banks"))


@blueprint.route("/admin/banks/<int:bid>/toggle", methods=["POST"])
@_sf_require("admin")
def bank_toggle(bid):
    row = query("SELECT * FROM sf_bank_accounts WHERE id=?", (bid,))
    if not row: abort(404)
    new_state = 0 if row[0]['is_active'] else 1
    execute("UPDATE sf_bank_accounts SET is_active=? WHERE id=?", (new_state, bid))
    flash(f"Bank account {'activated' if new_state else 'deactivated'}.", "success")
    return redirect(url_for("sales_force.admin_banks"))


@blueprint.route("/admin/banks/<int:bid>/delete", methods=["POST"])
@_sf_require("admin")
def bank_delete(bid):
    row = query("SELECT * FROM sf_bank_accounts WHERE id=?", (bid,))
    if not row: abort(404)
    # Check if used in payments
    used = query("SELECT COUNT(*) AS cnt FROM sf_payments WHERE bank_account_id=?", (bid,))
    if used[0]['cnt'] > 0:
        flash("Cannot delete: this account is linked to existing payments.", "danger")
        return redirect(url_for("sales_force.admin_banks"))
    execute("DELETE FROM sf_bank_accounts WHERE id=?", (bid,))
    flash("Bank account deleted.", "warning")
    return redirect(url_for("sales_force.admin_banks"))


# ════════════════════════════════════════════════════════════════════════════
# ADMIN — STATUS MANAGEMENT
# ════════════════════════════════════════════════════════════════════════════

@blueprint.route("/admin/statuses")
@_sf_require("admin")
def admin_statuses():
    statuses = query("SELECT * FROM sf_statuses ORDER BY order_index")
    return render_template("modules/sales_force/admin_statuses.html", statuses=statuses)


@blueprint.route("/admin/statuses/add", methods=["POST"])
@_sf_require("admin")
def status_add():
    name  = request.form.get('name','').strip()
    color = request.form.get('color','#6c757d').strip()
    if not name:
        flash("Status name is required.", "danger")
        return redirect(url_for("sales_force.admin_statuses"))
    if query("SELECT id FROM sf_statuses WHERE name=?", (name,)):
        flash(f"'{name}' already exists.", "danger")
        return redirect(url_for("sales_force.admin_statuses"))
    order = (query("SELECT MAX(order_index) AS m FROM sf_statuses")[0]['m'] or 0) + 1
    execute("INSERT INTO sf_statuses (name,color,order_index,is_system) VALUES(?,?,?,0)", (name,color,order))
    flash(f"Status '{name}' added.", "success")
    return redirect(url_for("sales_force.admin_statuses"))


@blueprint.route("/admin/statuses/<int:sid>/edit", methods=["POST"])
@_sf_require("admin")
def status_edit(sid):
    row = query("SELECT * FROM sf_statuses WHERE id=?", (sid,))
    if not row: abort(404)
    name  = request.form.get('name','').strip()
    color = request.form.get('color','#6c757d').strip()
    if not name:
        flash("Status name is required.", "danger")
        return redirect(url_for("sales_force.admin_statuses"))
    if query("SELECT id FROM sf_statuses WHERE name=? AND id!=?", (name, sid)):
        flash(f"'{name}' already exists.", "danger")
        return redirect(url_for("sales_force.admin_statuses"))
    execute("UPDATE sf_statuses SET name=?, color=? WHERE id=?", (name, color, sid))
    flash(f"Status updated to '{name}'.", "success")
    return redirect(url_for("sales_force.admin_statuses"))


@blueprint.route("/admin/statuses/<int:sid>/move", methods=["POST"])
@_sf_require("admin")
def status_move(sid):
    """Swap order_index with the next neighbour (up or down)."""
    direction = request.form.get("direction", "up")
    row = query("SELECT * FROM sf_statuses WHERE id=?", (sid,))
    if not row: abort(404)
    cur = row[0]
    if direction == "up":
        nb = query("SELECT * FROM sf_statuses WHERE order_index < ? ORDER BY order_index DESC LIMIT 1", (cur['order_index'],))
    else:
        nb = query("SELECT * FROM sf_statuses WHERE order_index > ? ORDER BY order_index ASC  LIMIT 1", (cur['order_index'],))
    if nb:
        n = nb[0]
        execute("UPDATE sf_statuses SET order_index=? WHERE id=?", (n['order_index'], sid))
        execute("UPDATE sf_statuses SET order_index=? WHERE id=?", (cur['order_index'], n['id']))
    return redirect(url_for("sales_force.admin_statuses"))


@blueprint.route("/admin/statuses/<int:sid>/delete", methods=["POST"])
@_sf_require("admin")
def status_delete(sid):
    row = query("SELECT * FROM sf_statuses WHERE id=?", (sid,))
    if not row: abort(404)
    if row[0]['is_system']:
        flash("Built-in statuses cannot be deleted.", "danger")
        return redirect(url_for("sales_force.admin_statuses"))
    if query("SELECT COUNT(*) AS c FROM sf_sales WHERE status_id=?", (sid,))[0]['c'] > 0:
        flash("Cannot delete: status is in use.", "danger")
        return redirect(url_for("sales_force.admin_statuses"))
    execute("DELETE FROM sf_statuses WHERE id=?", (sid,))
    flash("Status deleted.", "warning")
    return redirect(url_for("sales_force.admin_statuses"))