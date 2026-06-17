"""
modules/production/views/main.py
Production module view functions migrated from Flask to Django.
"""
import json
import os
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.http import JsonResponse
from django.db import transaction
from django.utils import timezone
from core.decorators import require_permission
from modules.production.models import (
    ProdStatus, ProdOrder, ProdFormField, ProdOrderData, ProdTimeline
)
from modules.sales_force.models import SfSale, SfStatus


# ─── Helper Functions ──────────────────────────────────────────────────────────

def _is_manager(user):
    """Check if user has manager-level access."""
    role = (user.role_name or "").lower()
    return 'admin' in role or 'manager' in role


def _get_pending_production_orders():
    """Get sales marked as 'On Production' that haven't been confirmed by production team."""
    on_prod_status = SfStatus.objects.filter(name="On Production").first()
    if not on_prod_status:
        return []
    
    # Get sales with "On Production" status
    sales = SfSale.objects.filter(
        status=on_prod_status
    ).select_related(
        'customer', 'assigned_to', 'status'
    ).order_by('-created_at')
    
    # Get existing production orders
    existing_sale_ids = ProdOrder.objects.values_list('sale_id', flat=True)
    
    result = []
    for sale in sales:
        prod_order = ProdOrder.objects.filter(sale=sale).first()
        row = {
            'id': sale.id,
            'sale_ref': sale.sale_ref,
            'name': sale.name,
            'total_amount': sale.total_amount,
            'customer_name': sale.customer.name if sale.customer else None,
            'customer_phone': sale.customer.phone if sale.customer else None,
            'agent_name': sale.assigned_to.username if sale.assigned_to else None,
            'created_at': sale.created_at,
            'prod_order_id': prod_order.id if prod_order else None,
            'confirmed_at': prod_order.confirmed_at if prod_order else None,
            'confirmed_by': prod_order.confirmed_by.username if prod_order and prod_order.confirmed_by else None,
        }
        result.append(row)
    
    return result


def _get_production_orders(status_filter=None):
    """Get all production orders with their current status."""
    orders = ProdOrder.objects.select_related(
        'sale', 'sale__customer', 'status', 'confirmed_by'
    ).all()
    
    if status_filter:
        orders = orders.filter(status__name=status_filter)
    
    result = []
    for order in orders:
        # Get last updated from timeline or created_at
        last_event = order.timeline_events.first()
        last_updated = last_event.created_at if last_event else order.created_at
        
        row = {
            'id': order.id,
            'sale_id': order.sale.id,
            'sale_ref': order.sale.sale_ref,
            'sale_name': order.sale.name,
            'total_amount': order.sale.total_amount,
            'customer_name': order.sale.customer.name if order.sale.customer else None,
            'customer_phone': order.sale.customer.phone if order.sale.customer else None,
            'status_name': order.status.name if order.status else 'Received',
            'status_color': order.status.color if order.status else '#6c757d',
            'confirmed_by_name': order.confirmed_by.username if order.confirmed_by else None,
            'confirmed_at': order.confirmed_at,
            'last_updated': last_updated,
        }
        result.append(row)
    
    return result


def _get_prod_order(prod_order_id):
    """Get a single production order with all details."""
    order = get_object_or_404(ProdOrder, pk=prod_order_id)
    
    # Build order dict
    result = {
        'id': order.id,
        'sale_id': order.sale.id,
        'sale_ref': order.sale.sale_ref,
        'name': order.sale.name,
        'description': order.sale.description,
        'total_amount': order.sale.total_amount,
        'status_id': order.status.id if order.status else None,
        'status_name': order.status.name if order.status else None,
        'status_color': order.status.color if order.status else None,
        'sale_status_name': order.sale.status.name if order.sale.status else None,
        'production_module_no': order.sale.production_module_no,
        'production_image': order.sale.production_image,
        'customer_name': order.sale.customer.name if order.sale.customer else None,
        'customer_phone': order.sale.customer.phone if order.sale.customer else None,
        'customer_email': order.sale.customer.email if order.sale.customer else None,
        'customer_company': order.sale.customer.company if order.sale.customer else None,
        'customer_address': order.sale.customer.address if order.sale.customer else None,
        'agent_name': order.sale.assigned_to.username if order.sale.assigned_to else None,
        'confirmed_by_name': order.confirmed_by.username if order.confirmed_by else None,
        'confirmed_at': order.confirmed_at,
        'created_at': order.created_at,
    }
    
    # Get form fields and their values
    fields = ProdFormField.objects.filter(is_active=True).order_by('sort_order')
    form_fields = []
    for field in fields:
        data_entry = ProdOrderData.objects.filter(
            prod_order=order, field=field
        ).first()
        field_dict = {
            'id': field.id,
            'field_name': field.field_name,
            'field_label': field.field_label,
            'field_type': field.field_type,
            'options': field.options,
            'is_required': field.is_required,
            'sort_order': field.sort_order,
            'field_value': data_entry.field_value if data_entry else None,
        }
        form_fields.append(field_dict)
    result['form_fields'] = form_fields
    
    # Get timeline
    timeline = order.timeline_events.select_related(
        'status', 'created_by'
    ).order_by('-created_at')
    timeline_list = []
    for event in timeline:
        timeline_list.append({
            'id': event.id,
            'status_id': event.status.id if event.status else None,
            'status_name': event.status.name if event.status else None,
            'status_color': event.status.color if event.status else None,
            'notes': event.notes,
            'created_by_name': event.created_by.username if event.created_by else 'System',
            'created_at': event.created_at,
        })
    result['timeline'] = timeline_list
    
    return result


def _get_form_fields():
    """Get all active form fields for configuration."""
    fields = ProdFormField.objects.all().order_by('sort_order')
    return [
        {
            'id': f.id,
            'field_name': f.field_name,
            'field_label': f.field_label,
            'field_type': f.field_type,
            'options': f.options,
            'is_required': f.is_required,
            'sort_order': f.sort_order,
            'is_active': f.is_active,
        }
        for f in fields
    ]


def _save_prod_image(file_obj, order_id):
    """Save uploaded production image; return filename or None."""
    if not file_obj or not file_obj.name:
        return None
    
    allowed_extensions = {'png', 'jpg', 'jpeg', 'gif', 'webp'}
    ext = file_obj.name.rsplit('.', 1)[-1].lower() if '.' in file_obj.name else ''
    
    if ext not in allowed_extensions:
        return None
    
    import uuid
    filename = f'order_{order_id}_{uuid.uuid4().hex[:8]}.{ext}'
    
    # Save to media/production_images
    from django.conf import settings
    save_dir = os.path.join(settings.MEDIA_ROOT, 'production_images')
    os.makedirs(save_dir, exist_ok=True)
    
    filepath = os.path.join(save_dir, filename)
    with open(filepath, 'wb+') as destination:
        for chunk in file_obj.chunks():
            destination.write(chunk)
    
    return filename


# ════════════════════════════════════════════════════════════════════════════
# DASHBOARD / LIST
# ════════════════════════════════════════════════════════════════════════════

@require_permission("production", "view")
def index(request):
    """Show all production orders."""
    status_filter = request.GET.get('status', '').strip()
    search = request.GET.get('search', '').strip()
    
    orders = _get_production_orders(status_filter if status_filter else None)
    
    # Filter by search
    if search:
        orders = [
            o for o in orders
            if (o.get('sale_ref') and search.lower() in o['sale_ref'].lower()) or
               (o.get('customer_name') and search.lower() in o['customer_name'].lower()) or
               (o.get('sale_name') and search.lower() in o['sale_name'].lower())
        ]
    
    statuses = ProdStatus.objects.all()
    
    # Calculate counts
    status_counts = {}
    for status in statuses:
        status_counts[status.name] = ProdOrder.objects.filter(status=status).count()
    
    pending_count = len(_get_pending_production_orders())
    in_production_count = ProdOrder.objects.filter(
        status__name__icontains='progress'
    ).count()
    completed_count = ProdOrder.objects.filter(
        status__name__icontains='complete'
    ).count()
    
    return render(request, "modules/production/index.html", {
        'orders': orders,
        'statuses': statuses,
        'current_status': status_filter,
        'status_counts': status_counts,
        'pending_count': pending_count,
        'in_production_count': in_production_count,
        'completed_count': completed_count,
        'search': search,
    })


# ════════════════════════════════════════════════════════════════════════════
# PENDING ORDERS (Awaiting Confirmation)
# ════════════════════════════════════════════════════════════════════════════

@require_permission("production", "view")
def pending(request):
    """Show sales waiting for production confirmation."""
    orders = _get_pending_production_orders()
    return render(request, "modules/production/pending.html", {'orders': orders})


@require_permission("production", "edit")
@transaction.atomic
def confirm_order(request, sale_id):
    """Production team confirms receipt of a sale order."""
    # Check if already confirmed
    existing = ProdOrder.objects.filter(sale_id=sale_id).first()
    if existing:
        messages.warning(request, "Order already confirmed.")
        return redirect('production:view_order', prod_order_id=existing.id)
    
    sale = get_object_or_404(SfSale, pk=sale_id)
    received_status = ProdStatus.objects.filter(name='Received').first()
    
    # Create production order
    prod_order = ProdOrder.objects.create(
        sale=sale,
        confirmed_by=request.user,
        confirmed_at=timezone.now(),
        status=received_status
    )
    
    # Add timeline entry
    ProdTimeline.objects.create(
        prod_order=prod_order,
        status=received_status,
        notes='Order confirmed by production team',
        created_by=request.user
    )
    
    messages.success(request, "Order confirmed successfully!")
    return redirect('production:view_order', prod_order_id=prod_order.id)


# ════════════════════════════════════════════════════════════════════════════
# VIEW SINGLE ORDER
# ════════════════════════════════════════════════════════════════════════════

@require_permission("production", "view")
def view_order(request, prod_order_id):
    """View a single production order with details and timeline."""
    order = _get_prod_order(prod_order_id)
    statuses = ProdStatus.objects.all()
    return render(request, "modules/production/view.html", {
        'order': order,
        'statuses': statuses,
    })


# ════════════════════════════════════════════════════════════════════════════
# EDIT PRODUCTION DETAILS (Customizable Form)
# ════════════════════════════════════════════════════════════════════════════

@require_permission("production", "edit")
def edit_order(request, prod_order_id):
    """Edit production details using customizable form."""
    order = _get_prod_order(prod_order_id)
    
    if request.method == "POST":
        # Save form field values
        for field in order['form_fields']:
            field_name = field['field_name']
            value = request.POST.get(field_name, '')
            
            # Handle image upload
            if field['field_type'] == 'image' and field_name in request.FILES:
                file = request.FILES[field_name]
                if file and file.name:
                    value = _save_prod_image(file, prod_order_id)
            
            # Save or update field value
            prod_order = ProdOrder.objects.get(pk=prod_order_id)
            prod_field = ProdFormField.objects.get(pk=field['id'])
            
            ProdOrderData.objects.update_or_create(
                prod_order=prod_order,
                field=prod_field,
                defaults={
                    'field_value': value,
                    'updated_by': request.user,
                }
            )
        
        messages.success(request, "Production details updated successfully!")
        return redirect('production:view_order', prod_order_id=prod_order_id)
    
    return render(request, "modules/production/edit.html", {'order': order})


# ════════════════════════════════════════════════════════════════════════════
# UPDATE STATUS
# ════════════════════════════════════════════════════════════════════════════

@require_permission("production", "edit")
@transaction.atomic
def update_status(request, prod_order_id):
    """Update production order status and add timeline entry."""
    new_status_id = request.POST.get('status_id')
    notes = request.POST.get('notes', '').strip()
    
    if not new_status_id:
        messages.warning(request, "Please select a status.")
        return redirect('production:view_order', prod_order_id=prod_order_id)
    
    new_status = get_object_or_404(ProdStatus, pk=new_status_id)
    prod_order = get_object_or_404(ProdOrder, pk=prod_order_id)
    
    # Update order status
    prod_order.status = new_status
    prod_order.save()
    
    # Add timeline entry
    ProdTimeline.objects.create(
        prod_order=prod_order,
        status=new_status,
        notes=notes,
        created_by=request.user
    )
    
    messages.success(request, "Status updated successfully!")
    return redirect('production:view_order', prod_order_id=prod_order_id)


# ════════════════════════════════════════════════════════════════════════════
# FORM FIELD CONFIGURATION (Admin Only)
# ════════════════════════════════════════════════════════════════════════════

@require_permission("production", "admin")
def configure_form(request):
    """Configure customizable form fields (admin only)."""
    fields = _get_form_fields()
    return render(request, "modules/production/configure_form.html", {'fields': fields})


@require_permission("production", "admin")
@transaction.atomic
def add_form_field(request):
    """Add a new form field."""
    field_name = request.POST.get('field_name', '').strip().lower().replace(' ', '_')
    field_label = request.POST.get('field_label', '').strip()
    field_type = request.POST.get('field_type', 'text')
    is_required = bool(request.POST.get('is_required'))
    sort_order = int(request.POST.get('sort_order', 0))
    options = request.POST.get('options', '').strip() or None
    
    if not field_name or not field_label:
        messages.error(request, "Field name and label are required.")
        return redirect('production:configure_form')
    
    try:
        ProdFormField.objects.create(
            field_name=field_name,
            field_label=field_label,
            field_type=field_type,
            options=options,
            is_required=is_required,
            sort_order=sort_order,
        )
        messages.success(request, "Form field added successfully!")
    except Exception as e:
        messages.error(request, f"Error adding field: {str(e)}")
    
    return redirect('production:configure_form')


@require_permission("production", "admin")
@transaction.atomic
def toggle_form_field(request, field_id):
    """Toggle form field active/inactive."""
    field = get_object_or_404(ProdFormField, pk=field_id)
    field.is_active = not field.is_active
    field.save()
    messages.success(request, "Field status updated.")
    return redirect('production:configure_form')


# ════════════════════════════════════════════════════════════════════════════
# PROGRESS TRACKING API
# ════════════════════════════════════════════════════════════════════════════

@require_permission("production", "view")
def get_progress(request, prod_order_id):
    """API endpoint to get production progress."""
    order = _get_prod_order(prod_order_id)
    if not order:
        return JsonResponse({"error": "Order not found"}, status=404)
    
    # Calculate progress percentage based on timeline
    total_stages = ProdStatus.objects.count()
    current_stage = 1
    if order.get('status_id'):
        stage = ProdStatus.objects.filter(id=order['status_id']).first()
        if stage:
            current_stage = stage.order_index
    
    progress_pct = round((current_stage / total_stages) * 100) if total_stages > 0 else 0
    
    timeline_data = []
    for event in order.get('timeline', []):
        timeline_data.append({
            'id': event['id'],
            'status_name': event['status_name'],
            'status_color': event['status_color'],
            'notes': event['notes'],
            'created_by_name': event['created_by_name'],
            'created_at': event['created_at'].isoformat() if event['created_at'] else None,
        })
    
    return JsonResponse({
        "order_id": order['id'],
        "sale_ref": order.get('sale_ref'),
        "customer": order.get('customer_name'),
        "current_status": order.get('status_name'),
        "status_color": order.get('status_color'),
        "progress_percentage": progress_pct,
        "confirmed_at": order.get('confirmed_at').isoformat() if order.get('confirmed_at') else None,
        "last_updated": timeline_data[0]['created_at'] if timeline_data else None,
        "timeline": timeline_data,
    })
