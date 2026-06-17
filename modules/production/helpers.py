"""
modules/production/helpers.py
Shared helpers for production module views.
"""
import os
import json
from django.conf import settings
from django.db.models import Sum, Q
from modules.production.models import (
    ProdOrder, ProdStatus, ProdFormField, ProdOrderData, ProdTimeline
)
from modules.sales_force.models import SfSale, SfStatus as SfStatusModel
from core.models import User


PROD_IMG_FOLDER = os.path.join("static", "production_images")
ALLOWED_IMG_EXT = {"png", "jpg", "jpeg", "gif", "webp"}


# ── Role helpers ─────────────────────────────────────────────────────────────

def is_manager(user) -> bool:
    """Check if user has manager or admin role."""
    role = (user.role_name or "").lower()
    return "admin" in role or "manager" in role


def is_admin(user) -> bool:
    """Check if user has admin or super_admin role."""
    role = (user.role_name or "").lower()
    return "admin" in role


# ── Queryset helpers ──────────────────────────────────────────────────────────

def get_pending_production_orders():
    """Get sales marked as 'On Production' not yet confirmed by production team."""
    from django.db import connection
    with connection.cursor() as cursor:
        cursor.execute("""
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
            LEFT JOIN production_prodorder po ON po.sale_id_id = s.id
            WHERE st.name = 'On Production'
            ORDER BY s.created_at DESC
        """)
        columns = [col[0] for col in cursor.description]
        return [dict(zip(columns, row)) for row in cursor.fetchall()]


def get_production_orders(status_filter=None):
    """Get all production orders with their current status."""
    qs = (
        ProdOrder.objects
        .select_related("sale_id", "sale_id__customer", "status", "confirmed_by")
        .prefetch_related("timeline")
        .order_by("-created_at")
    )
    
    if status_filter:
        qs = qs.filter(status__name=status_filter)
    
    return qs


def get_prod_order(prod_order_id):
    """Get a single production order with all details."""
    try:
        order = ProdOrder.objects.select_related(
            "sale_id", "sale_id__customer", "sale_id__status",
            "sale_id__assigned_to", "status", "confirmed_by"
        ).get(pk=prod_order_id)
        
        # Get form fields and their values
        form_fields = []
        for field in ProdFormField.objects.filter(is_active=True).order_by("sort_order"):
            try:
                data = ProdOrderData.objects.get(prod_order=order, field=field)
                field.field_value = data.field_value
            except ProdOrderData.DoesNotExist:
                field.field_value = None
            form_fields.append(field)
        
        order.form_fields = form_fields
        
        # Get timeline
        order.timeline = list(order.timeline.all())
        
        return order
    except ProdOrder.DoesNotExist:
        return None


def get_form_fields():
    """Get all form fields ordered by sort_order."""
    return ProdFormField.objects.order_by("sort_order")


# ── Image upload helper ───────────────────────────────────────────────────────

def save_prod_image(file_obj, order_id: int) -> str:
    """Save uploaded production image; return filename or empty string."""
    if not file_obj or not file_obj.name:
        return ""
    
    ext = file_obj.name.rsplit(".", 1)[-1].lower()
    if ext not in ALLOWED_IMG_EXT:
        return ""
    
    filename = f"order_{order_id}_{file_obj.name}"
    save_dir = os.path.join(settings.BASE_DIR, PROD_IMG_FOLDER)
    os.makedirs(save_dir, exist_ok=True)
    
    filepath = os.path.join(save_dir, filename)
    with open(filepath, "wb+") as dest:
        for chunk in file_obj.chunks():
            dest.write(chunk)
    
    return filename
