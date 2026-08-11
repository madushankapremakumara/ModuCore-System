"""
modules/production/views/main.py
Main production views - index, pending, confirm, view, edit.
"""
import os
import re
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.db import transaction
from django.utils import timezone
from django.conf import settings
from django.http import FileResponse, Http404

from core.decorators import require_permission
from core.audit import log_action
from core.pagination import paginate
from modules.production.models import ProdOrder, ProdStatus, ProdFormField, ProdOrderData, ProdTimeline
from modules.production.helpers import (
    is_production_manager,
    get_pending_production_orders,
    get_production_orders,
    get_production_orders_with_details,
    get_prod_order,
    get_form_fields,
    get_all_statuses,
    get_status_counts,
)


# Production image upload settings
PROD_IMG_FOLDER = os.path.join("static", "production_images")
ALLOWED_IMG_EXT = {"png", "jpg", "jpeg", "gif", "webp"}


@require_permission("production", "view")
def index(request):
    """Show all production orders."""
    status_filter = request.GET.get("status", "").strip()
    search = request.GET.get("search", "").strip()
    
    orders = get_production_orders_with_details(status_filter if status_filter else None, search if search else None)
    statuses = get_all_statuses()
    status_counts = get_status_counts()
    
    # Calculate stats — counted across the whole filtered set, not just the
    # current page, so the cards keep showing totals once paginated.
    total_count = orders.count()
    pending_count = status_counts.get("Received", 0)
    in_production_count = status_counts.get("In Progress", 0) + status_counts.get("Quality Check", 0)
    completed_count = status_counts.get("Completed", 0)

    return render(request, "modules/production/index.html", {
        "orders": paginate(request, orders),
        "statuses": statuses,
        "status_counts": status_counts,
        "current_status": status_filter,
        "search": search,
        "total_count": total_count,
        "pending_count": pending_count,
        "in_production_count": in_production_count,
        "completed_count": completed_count,
        "is_manager": is_production_manager(request.user),
    })


@require_permission("production", "view")
def pending(request):
    """Show sales waiting for production confirmation."""
    pending_orders = get_pending_production_orders()
    return render(request, "modules/production/pending.html", {
        "orders": paginate(request, pending_orders),
    })


@require_permission("production", "edit")
@transaction.atomic
def confirm_order(request, sale_id):
    """Production team confirms receipt of a sale order."""
    from modules.sales_force.models import SfSale
    
    # Check if already confirmed
    existing = ProdOrder.objects.filter(sale_id=sale_id).first()
    if existing:
        messages.warning(request, "Order already confirmed.")
        return redirect("production:view_order", prod_order_id=existing.id)
    
    # Get the sale
    sale = get_object_or_404(SfSale, pk=sale_id)
    
    # Get the "Received" status
    received_status = ProdStatus.objects.filter(name="Received").first()
    if not received_status:
        messages.error(request, "Default 'Received' status not found.")
        return redirect("production:pending")
    
    # Create production order
    prod_order = ProdOrder.objects.create(
        sale=sale,
        status=received_status,
        confirmed_by=request.user,
        confirmed_at=timezone.now(),
    )
    
    # Add timeline entry
    ProdTimeline.objects.create(
        prod_order=prod_order,
        status=received_status,
        notes="Order confirmed by production team",
        created_by=request.user,
    )
    
    # Notify sales person about order confirmation
    from core.notifications import notify_user
    notify_user(
        sale.assigned_to,
        f"✅ Production confirmed your order {sale.sale_ref}",
        module="production",
        verb="order.confirmed",
        link=f"/m/production/order/{prod_order.id}/",
    )
    
    # Log the action for audit trail
    log_action(
        request.user.id,
        request.user.username,
        "production.order_confirmed",
        target=f"order:{prod_order.id}",
        detail=f"Confirmed production order for sale {sale.sale_ref}",
        ip=request.META.get("REMOTE_ADDR"),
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
    
    statuses = get_all_statuses()
    return render(request, "modules/production/view.html", {
        "order": order,
        "statuses": statuses,
    })


@require_permission("production", "edit")
@transaction.atomic
def edit_order(request, prod_order_id):
    """Edit production details using customizable form."""
    order = get_prod_order(prod_order_id)
    if not order:
        messages.error(request, "Production order not found.")
        return redirect("production:index")
    
    if request.method == "POST":
        # --- Permanent sale-backed fields (Module Number & Module Image) ---
        # These live on the linked sale, not on ProdOrderData, and are always
        # present regardless of the configurable form fields.
        sale = order.sale
        if sale:
            sale_update_fields = []

            new_module_no = request.POST.get("production_module_no", "").strip()
            if new_module_no != sale.production_module_no:
                sale.production_module_no = new_module_no
                sale_update_fields.append("production_module_no")

            module_img = request.FILES.get("production_image")
            if module_img and module_img.name:
                img_name = save_prod_image(module_img, prod_order_id)
                if img_name:
                    sale.production_image = img_name
                    sale_update_fields.append("production_image")

            if sale_update_fields:
                sale.save(update_fields=sale_update_fields)

        # Save form field values
        for field in order.form_fields:
            field_name = field.field_name
            value = request.POST.get(field_name, "")

            # Handle image upload
            if field.field_type == "image":
                file = request.FILES.get(field_name)
                if file and file.name:
                    filename = save_prod_image(file, prod_order_id)
                    if filename:
                        value = filename

            # Save or update field value
            ProdOrderData.objects.update_or_create(
                prod_order=order,
                field=field,
                defaults={
                    "field_value": value,
                    "updated_by": request.user,
                }
            )

        # Log the action for audit trail
        log_action(
            request.user.id,
            request.user.username,
            "production.order_edited",
            target=f"order:{prod_order_id}",
            detail=f"Updated production order {prod_order_id} details",
            ip=request.META.get("REMOTE_ADDR"),
        )

        messages.success(request, "Production details updated successfully!")
        return redirect("production:view_order", prod_order_id=prod_order_id)

    return render(request, "modules/production/edit.html", {
        "order": order,
        "statuses": get_all_statuses(),
    })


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
    old_status_name = order.status.name if order.status else "Unknown"
    order.status = new_status
    order.updated_at = timezone.now()
    order.save(update_fields=["status", "updated_at"])
    
    # Add timeline entry
    ProdTimeline.objects.create(
        prod_order=order,
        status=new_status,
        notes=notes,
        created_by=request.user,
    )
    
    # Notify sales person about status change
    from core.notifications import notify_user
    notify_user(
        order.sale.assigned_to if order.sale else None,
        f"📊 Order {order.sale.sale_ref if order.sale else f'#{order.id}'} status updated to {new_status.name}",
        module="production",
        verb="order.status_changed",
        link=f"/m/production/order/{order.id}/",
    )
    
    # Log the action for audit trail
    log_action(
        request.user.id,
        request.user.username,
        "production.status_updated",
        target=f"order:{prod_order_id}",
        detail=f"Updated status from '{old_status_name}' to '{new_status.name}' for order {prod_order_id}",
        ip=request.META.get("REMOTE_ADDR"),
    )
    
    messages.success(request, "Status updated successfully!")
    return redirect("production:view_order", prod_order_id=prod_order_id)


@require_permission("production", "admin")
def configure_form(request):
    """Configure customizable form fields (admin only)."""
    fields = get_form_fields()
    return render(request, "modules/production/configure_form.html", {
        "fields": fields,
    })


@require_permission("production", "admin")
@transaction.atomic
def add_form_field(request):
    """Add a new form field."""
    field_label = request.POST.get("field_label", "").strip()
    field_type = request.POST.get("field_type", "text")
    is_required = bool(request.POST.get("is_required"))
    sort_order = int(request.POST.get("sort_order", 0) or 0)
    options = request.POST.get("options", "").strip() or ""
    
    # Auto-generate field_name from field_label
    field_name = field_label.lower()
    field_name = re.sub(r"[^a-z0-9\s]", "", field_name)
    field_name = re.sub(r"\s+", "_", field_name).strip("_")
    
    if not field_label:
        messages.error(request, "Field label is required.")
        return redirect("production:configure_form")
    
    try:
        ProdFormField.objects.create(
            field_name=field_name,
            field_label=field_label,
            field_type=field_type,
            options=options,
            is_required=is_required,
            sort_order=sort_order,
        )
        # Log the action for audit trail
        log_action(
            request.user.id,
            request.user.username,
            "production.form_field_added",
            target=f"form_field:{field_name}",
            detail=f"Added form field '{field_label}' ({field_type})",
            ip=request.META.get("REMOTE_ADDR"),
        )
        messages.success(request, "Form field added successfully!")
    except Exception as e:
        messages.error(request, f"Error adding field: {str(e)}")
    
    return redirect("production:configure_form")


@require_permission("production", "admin")
@transaction.atomic
def toggle_form_field(request, field_id):
    """Toggle form field active/inactive."""
    field = get_object_or_404(ProdFormField, pk=field_id)
    old_status = "active" if field.is_active else "inactive"
    field.is_active = not field.is_active
    field.save(update_fields=["is_active"])
    # Log the action for audit trail
    log_action(
        request.user.id,
        request.user.username,
        "production.form_field_toggled",
        target=f"form_field:{field_id}",
        detail=f"Toggled form field '{field.field_label}' from {old_status} to {'active' if field.is_active else 'inactive'}",
        ip=request.META.get("REMOTE_ADDR"),
    )
    messages.success(request, "Field status updated.")
    return redirect("production:configure_form")


@require_permission("production", "admin")
@transaction.atomic
def delete_form_field(request, field_id):
    """Delete a form field (admin only)."""
    field = get_object_or_404(ProdFormField, pk=field_id)
    field_name = field.field_label
    field.delete()
    # Log the action for audit trail
    log_action(
        request.user.id,
        request.user.username,
        "production.form_field_deleted",
        target=f"form_field:{field_id}",
        detail=f"Deleted form field '{field_name}'",
        ip=request.META.get("REMOTE_ADDR"),
    )
    messages.success(request, f"Form field '{field_name}' deleted successfully.")
    return redirect("production:configure_form")


@require_permission("production", "delete")
@transaction.atomic
def delete_order(request, prod_order_id):
    """Delete a production order (requires delete permission)."""
    order = get_object_or_404(ProdOrder, pk=prod_order_id)
    sale_ref = order.sale.sale_ref if order.sale else f"Order #{order.id}"
    
    if request.method == "POST":
        # Log the action for audit trail before deletion
        log_action(
            request.user.id,
            request.user.username,
            "production.order_deleted",
            target=f"order:{prod_order_id}",
            detail=f"Deleted production order '{sale_ref}'",
            ip=request.META.get("REMOTE_ADDR"),
        )
        order.delete()
        messages.success(request, f"Production order '{sale_ref}' deleted successfully.")
        return redirect("production:index")
    
    return render(request, "modules/production/confirm_delete.html", {
        "order": order,
    })


def save_prod_image(file_obj, prod_order_id):
    """Save uploaded production image; return filename or empty string."""
    if not file_obj or not file_obj.name:
        return ""
    
    ext = file_obj.name.rsplit(".", 1)[-1].lower()
    if ext not in ALLOWED_IMG_EXT:
        return ""
    
    # Sanitize filename (replace werkzeug's secure_filename)
    base_name = re.sub(r"[^\w\s-]", "", file_obj.name.rsplit(".", 1)[0])
    base_name = re.sub(r"[\s_]+", "_", base_name).strip("_")
    filename = f"order_{prod_order_id}_{base_name}.{ext}"
    
    save_dir = os.path.join(settings.BASE_DIR, PROD_IMG_FOLDER)
    os.makedirs(save_dir, exist_ok=True)
    
    filepath = os.path.join(save_dir, filename)
    with open(filepath, "wb+") as destination:
        for chunk in file_obj.chunks():
            destination.write(chunk)
    
    return filename


@require_permission("production", "view")
def get_progress(request, prod_order_id):
    """API endpoint to get production progress."""
    from django.http import JsonResponse
    
    order = get_prod_order(prod_order_id)
    if not order:
        return JsonResponse({"error": "Order not found"}, status=404)
    
    # Calculate progress percentage based on timeline
    total_stages = ProdStatus.objects.count()
    current_stage = 1
    if order.status:
        current_stage = order.status.order_index or 1
    
    progress_pct = round((current_stage / total_stages) * 100) if total_stages > 0 else 0
    
    timeline_data = [
        {
            "id": t.id,
            "status_name": t.status.name if t.status else None,
            "status_color": t.status.color if t.status else None,
            "notes": t.notes,
            "created_by": t.created_by.username if t.created_by else None,
            "created_at": t.created_at.isoformat() if t.created_at else None,
        }
        for t in order.timeline_entries
    ]
    
    return JsonResponse({
        "order_id": order.id,
        "sale_ref": order.sale.sale_ref if order.sale else None,
        "customer": order.sale.customer.name if order.sale and order.sale.customer else None,
        "current_status": order.status.name if order.status else None,
        "status_color": order.status.color if order.status else None,
        "progress_percentage": progress_pct,
        "confirmed_at": order.confirmed_at.isoformat() if order.confirmed_at else None,
        "last_updated": timeline_data[0]["created_at"] if timeline_data else None,
        "timeline": timeline_data,
    })


@require_permission("production", "view")
def serve_production_image(request, prod_order_id, filename):
    """Serve production images."""
    import mimetypes
    
    image_path = os.path.join(settings.BASE_DIR, PROD_IMG_FOLDER, filename)
    
    if not os.path.exists(image_path):
        raise Http404("Image not found")
    
    # Validate that the image belongs to the specified order
    # Accept multiple naming conventions:
    # 1. From production edit: order_{prod_order_id}_*.ext
    # 2. From sales_force with sale_id: sale_{sale_id}.ext
    # 3. From sales_force with module_no: {module_no}.ext (e.g., P2567.jpeg)
    
    # Get the sale associated with this production order to validate sale_ prefixed images
    try:
        order = ProdOrder.objects.select_related("sale").get(pk=prod_order_id)
        sale = order.sale
        sale_id = sale.id if sale else None
        module_no = sale.production_module_no if sale else None
    except ProdOrder.DoesNotExist:
        raise Http404("Production order not found")
    
    # Build list of valid prefixes
    valid_prefixes = [
        f"order_{prod_order_id}_",
        f"order_{prod_order_id}.",
    ]
    
    if sale_id:
        valid_prefixes.append(f"sale_{sale_id}.")
    
    if module_no:
        # Module number based filename (e.g., P2567.jpeg)
        module_base = module_no.replace(" ", "_")
        valid_prefixes.append(f"{module_base}.")
    
    is_valid = any(filename.startswith(prefix) for prefix in valid_prefixes)
    
    if not is_valid:
        raise Http404("Image not found")
    
    # Detect actual MIME type
    content_type, _ = mimetypes.guess_type(filename)
    return FileResponse(open(image_path, 'rb'), content_type=content_type or 'image/jpeg')
