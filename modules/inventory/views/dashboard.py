"""
modules/inventory/views/dashboard.py
"""
from django.shortcuts import render

from core.decorators import require_permission
from modules.inventory.models import InvCheckout, InvTransaction
from modules.inventory.helpers import (
    get_dashboard_stats, get_low_stock_items, get_overdue_checkouts,
)


@require_permission("inventory", "view")
def index(request):
    stats      = get_dashboard_stats()
    low_stock  = get_low_stock_items()
    overdue    = get_overdue_checkouts()
    recent_tx  = (
        InvTransaction.objects.select_related("item", "performed_by")[:5]
    )
    active_cos = (
        InvCheckout.objects
        .filter(actual_return__isnull=True)
        .select_related("item", "checked_out_by")[:8]
    )
    return render(request, "modules/inventory/index.html", {
        "stats":            stats,
        "low_stock":        low_stock,
        "overdue":          overdue,
        "recent_tx":        recent_tx,
        "active_checkouts": active_cos,
    })
