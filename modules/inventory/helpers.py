"""
modules/inventory/helpers.py
Shared query helpers used by more than one view module.
"""
import datetime

from django.db.models import Count, F

from modules.inventory.models import InvItem, InvCheckout


def get_low_stock_items():
    return (
        InvItem.objects
        .filter(item_type="consumable", quantity__lte=F("min_quantity"))
        .exclude(status="retired")
        .select_related("category")
        .order_by(F("quantity") - F("min_quantity"))
    )


def get_overdue_checkouts():
    return (
        InvCheckout.objects
        .filter(actual_return__isnull=True, expected_return__isnull=False,
                expected_return__lt=datetime.date.today())
        .select_related("item", "checked_out_by")
        .order_by("expected_return")
    )


def get_dashboard_stats():
    active_items = InvItem.objects.exclude(status="retired")
    total = active_items.count()
    by_type = {
        row["item_type"]: row["n"]
        for row in active_items.values("item_type").annotate(n=Count("id"))
    }
    active_checkouts = InvCheckout.objects.filter(actual_return__isnull=True).count()
    low_stock_count = get_low_stock_items().count()
    return {
        "total_items":       total,
        "by_type":           by_type,
        "active_checkouts":  active_checkouts,
        "low_stock_count":   low_stock_count,
    }
