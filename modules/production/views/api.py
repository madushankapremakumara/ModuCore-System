"""
modules/production/views/api.py
API endpoints for production module.
"""
from django.http import JsonResponse
from django.shortcuts import get_object_or_404

from core.decorators import require_permission
from modules.production.models import ProdOrder, ProdStatus
from modules.production.helpers import get_prod_order


@require_permission("production", "view")
def get_progress(request, prod_order_id):
    """API endpoint to get production progress."""
    order = get_prod_order(prod_order_id)
    if not order:
        return JsonResponse({"error": "Order not found"}, status=404)
    
    # Calculate progress percentage based on timeline
    total_stages = ProdStatus.objects.count()
    current_stage = 1
    if order.status:
        current_stage = order.status.order_index
    
    progress_pct = round((current_stage / total_stages) * 100) if total_stages > 0 else 0
    
    timeline_data = []
    for event in order.timeline:
        timeline_data.append({
            "id": event.id,
            "status_name": event.status.name if event.status else None,
            "status_color": event.status.color if event.status else None,
            "notes": event.notes,
            "created_by_name": event.created_by.username if event.created_by else "System",
            "created_at": event.created_at.isoformat() if event.created_at else None,
        })
    
    return JsonResponse({
        "order_id": order.id,
        "sale_ref": order.sale_id.sale_ref if order.sale_id else None,
        "customer": order.sale_id.customer.name if order.sale_id and order.sale_id.customer else None,
        "current_status": order.status.name if order.status else None,
        "status_color": order.status.color if order.status else None,
        "progress_percentage": progress_pct,
        "confirmed_at": order.confirmed_at.isoformat() if order.confirmed_at else None,
        "last_updated": timeline_data[0]["created_at"] if timeline_data else None,
        "timeline": timeline_data,
    })
