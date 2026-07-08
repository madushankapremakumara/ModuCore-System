"""
modules/sales_force/helpers.py
Shared helpers used across all sales_force views.
Replaces the Flask g.user-based helpers in __init__.py.
"""
from django.db.models import Sum
from modules.sales_force.models import (
    SfSale, SfStatus, SfCustomer, SfPayment,
    SfAdditionalCharge, SfNotification, CURRENCY
)
from core.models import User


# ── Role helpers ─────────────────────────────────────────────────────────────

def is_manager(user) -> bool:
    role = (user.role_name or "").lower()
    return "admin" in role or "manager" in role


def is_lb_admin(user) -> bool:
    role = (user.role_name or "").lower()
    return "admin" in role


# ── Sale queryset helpers ─────────────────────────────────────────────────────

def access_filter(user):
    """Return a dict of filter kwargs that restricts sales to what `user` can see."""
    if is_manager(user):
        return {}
    return {"assigned_to": user}


def get_sale_with_amounts(sale_id, user):
    """
    Fetch a single SfSale with paid_amount/balance annotations
    while respecting the agent visibility filter.
    Returns None if not found or not visible.
    """
    qs = (
        SfSale.objects
        .select_related("status", "customer", "assigned_to")
        .annotate(paid=Sum("payments__amount"))
        .filter(pk=sale_id)
        .filter(**access_filter(user))
    )
    sale = qs.first()
    if sale:
        sale.paid_amount  = sale.paid or 0.0
        sale.balance      = sale.total_amount - sale.paid_amount
    return sale


def get_sale_unrestricted(sale_id):
    """Fetch a sale without agent visibility restriction (for invoice views)."""
    qs = (
        SfSale.objects
        .select_related("status", "customer", "assigned_to")
        .annotate(paid=Sum("payments__amount"))
        .filter(pk=sale_id)
    )
    sale = qs.first()
    if sale:
        sale.paid_amount = sale.paid or 0.0
        sale.balance     = sale.total_amount - sale.paid_amount
    return sale


def generate_ref(sale_id: int) -> str:
    return f"SALE-{sale_id:04d}"


# ── Notifications ─────────────────────────────────────────────────────────────
# NOTE: SfNotification is this module's original, module-scoped notification
# store (kept for backward compatibility — e.g. invoices.py still reads/marks
# it directly). These two functions now *also* push into the core system-wide
# Notification model via core.notifications, so sales_force events show up
# in the global floating notification menu alongside core and other modules'
# events, without needing a separate UI just for this module.

def notify(user_id: int, message: str, link: str = ""):
    try:
        SfNotification.objects.create(user_id=user_id, message=message, link=link or "")
    except Exception:
        pass
    try:
        from core.notifications import notify_user
        notify_user(
            User.objects.filter(pk=user_id).first(), message,
            module="sales_force", link=link,
        )
    except Exception:
        pass


def sf_unread(user_id: int) -> int:
    try:
        return SfNotification.objects.filter(user_id=user_id, is_read=False).count()
    except Exception:
        return 0


def notify_admins(message: str, link: str = ""):
    try:
        admin_ids = User.objects.filter(
            role__name__in=["super_admin", "admin"]
        ).values_list("id", flat=True)
        SfNotification.objects.bulk_create([
            SfNotification(user_id=uid, message=message, link=link or "")
            for uid in admin_ids
        ])
    except Exception:
        pass
    try:
        from core.notifications import notify_admins as core_notify_admins
        core_notify_admins(message, module="sales_force", link=link)
    except Exception:
        pass


# ── Pricing helpers ───────────────────────────────────────────────────────────

def parse_charges(post):
    """
    Extract additional charge rows from request.POST.
    Returns (list of (desc, price, qty, amount), total).
    """
    descs  = post.getlist("charges_desc[]")
    prices = post.getlist("charges_price[]")
    qtys   = post.getlist("charges_qty[]")
    rows, total = [], 0.0
    for i in range(max(len(descs), len(prices), 0)):
        desc  = descs[i].strip()  if i < len(descs)  else ""
        try:
            price = float(prices[i]) if i < len(prices) and prices[i].strip() else 0.0
        except ValueError:
            price = 0.0
        try:
            qty = float(qtys[i]) if i < len(qtys) and qtys[i].strip() else 1.0
        except ValueError:
            qty = 1.0
        if desc or price > 0:
            amt = round(price * qty, 2)
            rows.append((desc, price, qty, amt))
            total += amt
    return rows, round(total, 2)


def calc_total(post):
    """
    Parse pricing fields and return:
    (unit_price, quantity, discount, discount_type, discount_amount, base_total, errors)
    """
    errors = []
    try:
        unit_price = float(post.get("unit_price") or 0)
        quantity   = float(post.get("quantity")   or 1)
    except ValueError:
        errors.append("Unit price and quantity must be valid numbers.")
        return 0, 1, 0, "percent", 0, 0, errors

    raw_disc = (post.get("discount") or "").strip()
    if raw_disc.endswith("%"):
        discount_type = "percent"
        discount      = float(raw_disc.rstrip("%").strip() or 0)
    else:
        discount_type = post.get("discount_type", "percent")
        discount      = float(raw_disc or 0)

    discount = max(0, discount)

    if unit_price > 0 and quantity > 0:
        subtotal = unit_price * quantity
        if discount_type == "percent":
            discount_amount = subtotal * min(discount, 100) / 100
        else:
            discount_amount = min(discount, subtotal)
        total = round(subtotal - discount_amount, 2)
    else:
        try:
            total = float(post.get("total_amount") or 0)
        except ValueError:
            errors.append("Total amount must be a valid number.")
            total = 0
        discount_amount = 0

    if total < 0:
        errors.append("Total amount cannot be negative.")

    return unit_price, quantity, discount, discount_type, discount_amount, total, errors


# ── Production image ──────────────────────────────────────────────────────────

import os
from django.conf import settings

PROD_IMG_FOLDER  = os.path.join("static", "production_images")
ALLOWED_IMG_EXT  = {"png", "jpg", "jpeg", "gif", "webp"}


def save_prod_image(file_obj, module_no: str, sale_id: int):
    """Save uploaded production image; return filename or empty string."""
    if not file_obj or not file_obj.name:
        return ""
    ext = file_obj.name.rsplit(".", 1)[-1].lower()
    if ext not in ALLOWED_IMG_EXT:
        return ""
    base     = module_no.replace(" ", "_") if module_no else f"sale_{sale_id}"
    filename = f"{base}.{ext}"
    save_dir = os.path.join(settings.BASE_DIR, PROD_IMG_FOLDER)
    os.makedirs(save_dir, exist_ok=True)
    with open(os.path.join(save_dir, filename), "wb+") as dest:
        for chunk in file_obj.chunks():
            dest.write(chunk)
    return filename


# ── Invoice factory ───────────────────────────────────────────────────────────

def get_or_create_invoice_no(sale):
    """
    Get existing invoice number for this sale, or generate a new one.
    Ensures all invoices for a sale share the same invoice number.
    """
    from modules.sales_force.models import SfInvoice
    from django.utils import timezone
    
    # Check if any invoice already exists for this sale
    existing_inv = SfInvoice.objects.filter(sale=sale).order_by('pk').first()
    if existing_inv and existing_inv.invoice_no:
        return existing_inv.invoice_no
    
    # Generate new invoice number based on sale reference
    invoice_no = f"INV-{timezone.now().year}-{sale.pk:04d}"
    return invoice_no


def make_invoice(sale, invoice_type: str, requested_by_user, deposit_pct: float = 50,
                 invoice_url: str = ""):
    """
    Create an SfInvoice record and notify admins.
    Returns (invoice_id, invoice_no).
    """
    from modules.sales_force.models import SfInvoice
    from django.utils import timezone

    deposit_pct    = max(1.0, min(100.0, float(deposit_pct)))
    total          = sale.total_amount or 0
    deposit_amount = round(total * deposit_pct / 100, 2) if invoice_type == "proforma" else total

    # Get or create the invoice number for this sale (shared across all invoices)
    invoice_no = get_or_create_invoice_no(sale)

    inv = SfInvoice.objects.create(
        sale           = sale,
        invoice_type   = invoice_type,
        deposit_pct    = deposit_pct,
        deposit_amount = deposit_amount,
        requested_by   = requested_by_user,
        status         = "pending",
        invoice_no     = invoice_no,
    )

    pct_str    = f"{deposit_pct:g}%"
    type_label = f"Deposit ({pct_str})" if invoice_type == "proforma" else "Final"
    notify_admins(
        f"[{type_label}] Invoice {inv.invoice_no} requested by "
        f"{requested_by_user.username} for sale {sale.sale_ref}.",
        link=invoice_url,
    )
    return inv.pk, inv.invoice_no


# ── Invoice existence check ───────────────────────────────────────────────────

def invoice_exists(sale_id, invoice_type):
    """
    Check if an active (non-rejected) invoice of given type already exists for a sale.
    Returns True if exists, False otherwise.
    """
    from modules.sales_force.models import SfInvoice
    return SfInvoice.objects.filter(
        sale_id=sale_id,
        invoice_type=invoice_type,
        status__in=["pending", "approved"]
    ).exists()


def has_any_invoice(sale_id):
    """
    Check if any active (non-rejected) invoice already exists for a sale.
    Used to determine if we should reuse an existing invoice number.
    Returns True if exists, False otherwise.
    """
    from modules.sales_force.models import SfInvoice
    return SfInvoice.objects.filter(
        sale_id=sale_id,
        status__in=["pending", "approved"]
    ).exists()
