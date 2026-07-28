"""
modules/inventory/views/dashboard.py

The module's landing page ("/m/inventory/") — a read-only summary view.
No forms are submitted here; every card/table just links out to the
categories / items / checkouts / transactions pages for actual editing.
"""
from django.shortcuts import render

from core.decorators import require_permission
from modules.inventory.models import InvCheckout, InvTransaction
from modules.inventory.helpers import (
    get_dashboard_stats, get_low_stock_items, get_overdue_checkouts,
)


@require_permission("inventory", "view")
def index(request):
    """
    Renders the dashboard: summary stat cards, plus four small preview
    lists (overdue returns, low stock, currently-out checkouts, recent
    transactions). Each preview list is intentionally capped/limited —
    the full lists live on their own pages (checkouts.html /
    transactions.html), reached via each card's "View all" / "Manage" link.
    """
    stats      = get_dashboard_stats()
    low_stock  = get_low_stock_items()
    overdue    = get_overdue_checkouts()

    # Last 5 stock movements across all consumables, newest first
    # (ordering comes from InvTransaction.Meta.ordering).
    recent_tx  = (
        InvTransaction.objects.select_related("item", "performed_by")[:5]
    )

    # Up to 8 portable-item checkouts that haven't been returned yet.
    # actual_return IS NULL is the "still checked out" signal — see the
    # note on InvCheckout in models.py.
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
