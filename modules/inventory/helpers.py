"""
modules/inventory/helpers.py

Shared query helpers used by more than one view module (dashboard.py and
checkouts.py both need "what's overdue", for example). Keeping these here
instead of duplicating the same filter logic in each view file means the
definition of "overdue" or "low stock" only has to change in one place.
"""
import datetime

from django.db.models import Count, F

from modules.inventory.models import InvItem, InvCheckout


def get_low_stock_items():
    """
    Consumable items whose current quantity has dropped to or below their
    configured min_quantity threshold. Retired items are excluded since
    there's no reason to restock something no longer in use.

    Ordered by "how far below the threshold" (most urgent first) — the
    F("quantity") - F("min_quantity") expression is negative or zero for
    anything actually low, so ascending order puts the worst shortfalls
    at the top.
    """
    return (
        InvItem.objects
        .filter(item_type="consumable", quantity__lte=F("min_quantity"))
        .exclude(status="retired")
        .select_related("category")
        .order_by(F("quantity") - F("min_quantity"))
    )


def get_overdue_checkouts():
    """
    Active checkouts (not yet returned) whose expected_return date has
    already passed. This is a live comparison against today's date each
    time it's called — "overdue" is never stored as a column, so it can't
    go stale.

    select_related() pulls in the item + user in the same query since
    every caller immediately displays both (avoids N+1 queries in the
    dashboard/checkouts templates).
    """
    return (
        InvCheckout.objects
        .filter(actual_return__isnull=True, expected_return__isnull=False,
                expected_return__lt=datetime.date.today())
        .select_related("item", "checked_out_by")
        .order_by("expected_return")
    )


def get_dashboard_stats():
    """
    Summary numbers shown in the row of cards at the top of the dashboard:
    total active items (grouped by type), how many portable items are
    currently checked out, and how many consumables are low on stock.

    "Active" = excludes items marked "retired" — retired items still exist
    in the DB for history but shouldn't count toward totals.
    """
    active_items = InvItem.objects.exclude(status="retired")
    total = active_items.count()

    # One query, grouped by item_type, instead of three separate .count()
    # calls — e.g. {"fixed": 2, "portable": 5, "consumable": 9}.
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
