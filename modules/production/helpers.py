"""
modules/production/helpers.py
Shared helper functions for production module views.
"""
from django.db.models import Sum, Count, Q
from modules.production.models import ProdOrder, ProdStatus, ProdFormField, ProdOrderData, ProdTimeline


def is_production_manager(user) -> bool:
    """Check if user has production manager or admin role."""
    role = (user.role_name or "").lower()
    return "admin" in role or "manager" in role or "production" in role


def get_pending_production_orders():
    """
    Get sales marked as 'On Production' that haven't been confirmed by production team.
    Returns queryset of SfSale objects with related data.
    """
    from modules.sales_force.models import SfSale, SfStatus
    
    # Find the "On Production" status
    on_prod_status = SfStatus.objects.filter(name="On Production").first()
    if not on_prod_status:
        return SfSale.objects.none()
    
    # Get sales with "On Production" status that don't have a prod_order yet
    pending_sales = SfSale.objects.filter(
        status=on_prod_status
    ).exclude(
        prod_order__isnull=False
    ).select_related(
        "status", "customer", "assigned_to"
    ).order_by("-created_at")
    
    return pending_sales


def get_production_orders(status_filter=None):
    """
    Get all production orders with their current status and related sale info.
    Optionally filter by status name.
    Returns a queryset with annotated fields for template use.
    """
    qs = (
        ProdOrder.objects
        .select_related("status", "sale", "sale__customer", "confirmed_by")
        .order_by("-updated_at")
    )
    
    if status_filter:
        qs = qs.filter(status__name=status_filter)
    
    return qs


def get_production_orders_with_details(status_filter=None, search=None):
    """
    Get all production orders with annotated details for template display.
    Includes sale_ref, customer_name, customer_phone, sale_name, confirmed_by_name, 
    status_name, and last_updated.
    """
    from django.db.models import F, Value, CharField
    from django.db.models.functions import Coalesce
    
    qs = (
        ProdOrder.objects
        .select_related("status", "sale", "sale__customer", "confirmed_by")
        .annotate(
            sale_ref=F("sale__sale_ref"),
            customer_name=F("sale__customer__name"),
            customer_phone=F("sale__customer__phone"),
            sale_name=F("sale__name"),
            confirmed_by_name=F("confirmed_by__username"),
            status_name=F("status__name"),
        )
        .order_by("-updated_at")
    )
    
    if status_filter:
        qs = qs.filter(status__name=status_filter)
    
    if search:
        from modules.sales_force.models import SfSale
        order_ids = ProdOrder.objects.filter(
            sale__sale_ref__icontains=search
        ).values_list("id", flat=True)
        order_ids |= ProdOrder.objects.filter(
            sale__name__icontains=search
        ).values_list("id", flat=True)
        order_ids |= ProdOrder.objects.filter(
            sale__customer__name__icontains=search
        ).values_list("id", flat=True)
        qs = qs.filter(id__in=list(order_ids))
    
    return qs


def get_status_counts():
    """Get count of orders per status."""
    counts = (
        ProdOrder.objects
        .values("status__name")
        .annotate(count=Count("id"))
    )
    return {item["status__name"]: item["count"] for item in counts}


def get_prod_order(prod_order_id):
    """
    Get a single production order with all details including form fields, values, and timeline.
    """
    try:
        order = ProdOrder.objects.select_related(
            "status", "sale", "sale__customer", "sale__status", "confirmed_by"
        ).get(pk=prod_order_id)
    except ProdOrder.DoesNotExist:
        return None
    
    # Get form fields and their values
    fields = ProdFormField.objects.filter(is_active=True).order_by("sort_order")
    form_fields = []
    for field in fields:
        try:
            data = ProdOrderData.objects.get(prod_order=order, field=field)
            field.field_value = data.field_value
        except ProdOrderData.DoesNotExist:
            field.field_value = ""
        form_fields.append(field)
    
    # Get timeline entries
    timeline_entries = list(
        ProdTimeline.objects
        .filter(prod_order=order)
        .select_related("status", "created_by")
        .order_by("-created_at")
    )
    
    order.form_fields = form_fields
    order.timeline_entries_list = timeline_entries
    
    return order


def get_form_fields():
    """Get all active form fields for configuration."""
    return ProdFormField.objects.filter(is_active=True).order_by("sort_order")


def get_all_statuses():
    """Get all production statuses ordered by order_index."""
    return ProdStatus.objects.order_by("order_index")
