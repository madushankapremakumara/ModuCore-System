"""
modules/production/views/main.py
Main production order views.
"""
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.db import transaction
from django.utils import timezone
from django.db.models import Count, Q

from core.decorators import require_permission, login_required
from modules.production.models import ProdOrder, ProdStatus, ProdFormField, ProdOrderData, ProdTimeline
from modules.production.helpers import (
    is_manager, is_admin, get_production_orders, get_pending_production_orders,
    get_prod_order, get_form_fields, save_prod_image
)
from modules.sales_force.models import SfSale, SfStatus as SfStatusModel


@require_permission("production", "view")
def index(request):
    """Show all production orders."""
    status_filter = request.GET.get("status", "").strip()
    orders = get_production_orders(status_filter if status_filter else None)
    statuses = ProdStatus.objects.order_by("order_index")
    
    # Calculate stats
    total_count = ProdOrder.objects.count()
    pending_count = 0  # Could calculate from pending sales
    in_production_count = ProdOrder.objects.filter(
        status__name__in=["In Progress", "Quality Check"]
    ).count()
    completed_count = ProdOrder.objects.filter(status__name="Completed").count()
    
    return render(request, "modules/production/index.html", {
        "orders": orders,
        "statuses": statuses,
        "current_status": status_filter,
        "total_count": total_count,
        "pending_count": pending_count,
        "in_production_count": in_production_count,
        "completed_count": completed_count,
    })


@require_permission("production", "view")
def pending(request):
    """Show sales waiting for production confirmation."""
    orders = get_pending_production_orders()
    return render(request, "modules/production/pending.html", {"orders": orders})


@require_permission("production", "edit")
@transaction.atomic
def confirm_order(request, sale_id):
    """Production team confirms receipt of a sale order."""
    # Check if already confirmed
    existing = ProdOrder.objects.filter(sale_id_id=sale_id).first()
    if existing:
        messages.warning(request, "Order already confirmed.")
        return redirect("production:view_order", prod_order_id=existing.id)
    
    # Get sale and create production order
    sale = get_object_or_404(SfSale, pk=sale_id)
    received_status = ProdStatus.objects.filter(name="Received").first()
    
    prod_order = ProdOrder.objects.create(
        sale_id=sale,
        confirmed_by=request.user,
        confirmed_at=timezone.now(),
        status=received_status
    )
    
    # Add timeline entry
    ProdTimeline.objects.create(
        prod_order=prod_order,
        status=received_status,
        notes="Order confirmed by production team",
        created_by=request.user
    )
    
    messages.success(request, "Order confirmed successfully!")
    return redirect("production:view_order", prod_order_id=prod_order.id)


@require_permission("production", "view")
def view_order(request, prod_order_id):
    """View a single production order with details and timeline."""
    order = get_prod_order(prod_order_id)
    if not order:
        messages.error(request, "Production order not found.")
        return redirect("production:index")
    
    statuses = ProdStatus.objects.order_by("order_index")
    return render(request, "modules/production/view.html", {
        "order": order,
        "statuses": statuses,
    })


@require_permission("production", "edit")
def edit_order(request, prod_order_id):
    """Edit production details using customizable form."""
    order = get_prod_order(prod_order_id)
    if not order:
        messages.error(request, "Production order not found.")
        return redirect("production:index")
    
    if request.method == "POST":
        # Save form field values
        for field in order.form_fields:
            field_name = field.field_name
            value = request.POST.get(field_name, "")
            
            # Handle image upload
            if field.field_type == "image":
                file = request.FILES.get(field_name)
                if file and file.name:
                    value = save_prod_image(file, prod_order_id)
            
            # Save or update field value
            ProdOrderData.objects.update_or_create(
                prod_order=order,
                field=field,
                defaults={"field_value": value, "updated_by": request.user}
            )
        
        messages.success(request, "Production details updated successfully!")
        return redirect("production:view_order", prod_order_id=prod_order_id)
    
    return render(request, "modules/production/edit.html", {"order": order})


@require_permission("production", "edit")
@transaction.atomic
def update_status(request, prod_order_id):
    """Update production order status and add timeline entry."""
    new_status_id = request.POST.get("status_id")
    notes = request.POST.get("notes", "").strip()
    
    if not new_status_id:
        messages.warning(request, "Please select a status.")
        return redirect("production:view_order", prod_order_id=prod_order_id)
    
    order = get_object_or_404(ProdOrder, pk=prod_order_id)
    new_status = get_object_or_404(ProdStatus, pk=new_status_id)
    
    # Update order status
    order.status = new_status
    order.save()
    
    # Add timeline entry
    ProdTimeline.objects.create(
        prod_order=order,
        status=new_status,
        notes=notes,
        created_by=request.user
    )
    
    messages.success(request, "Status updated successfully!")
    return redirect("production:view_order", prod_order_id=prod_order_id)
