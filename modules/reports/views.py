"""
modules/reports/views.py
Reports dashboard and detailed reports for sales_force, production, social_leads, and inventory.
"""
from datetime import datetime, time, timedelta
from urllib.parse import urlencode

from django.db.models import Count, F, Q, Sum
from django.db.models.functions import TruncDate, TruncMonth
from django.shortcuts import render
from django.utils import timezone
from django.utils.dateparse import parse_date

from core.decorators import require_permission

# Import models from other modules
from modules.inventory.models import InvCheckout, InvItem, InvTransaction
from modules.production.models import ProdOrder, ProdTimeline
from modules.sales_force.models import SfPayment, SfSale
from modules.social_leads.models import SocialLeadsLead


DEFAULT_REPORT_DAYS = 30
DAILY_TREND_MAX_DAYS = 120


def _resolve_date_range(request):
    """Parse and validate an inclusive custom date range from the query string.

    The default range is the last 30 days as per Reports Module requirements.
    """
    today = timezone.localdate()
    default_end = today
    default_start = today - timedelta(days=DEFAULT_REPORT_DAYS - 1)

    raw_start = request.GET.get("start_date", "").strip()
    raw_end = request.GET.get("end_date", "").strip()
    error = None

    if not raw_start and not raw_end:
        start_date = default_start
        end_date = default_end
        start_value = start_date.isoformat()
        end_value = end_date.isoformat()
    elif not raw_start or not raw_end:
        start_date = default_start
        end_date = default_end
        start_value = raw_start
        end_value = raw_end
        error = "Select both a start date and an end date. The default 30-day range is shown."
    else:
        parsed_start = parse_date(raw_start)
        parsed_end = parse_date(raw_end)
        if parsed_start is None or parsed_end is None:
            start_date = default_start
            end_date = default_end
            start_value = raw_start
            end_value = raw_end
            error = "Enter valid dates. The default 30-day range is shown."
        elif parsed_end < parsed_start:
            start_date = default_start
            end_date = default_end
            start_value = raw_start
            end_value = raw_end
            error = "End Date cannot be earlier than Start Date. The default 30-day range is shown."
        else:
            start_date = parsed_start
            end_date = parsed_end
            start_value = start_date.isoformat()
            end_value = end_date.isoformat()

    current_timezone = timezone.get_current_timezone()
    start_datetime = timezone.make_aware(datetime.combine(start_date, time.min), current_timezone)
    end_datetime_exclusive = timezone.make_aware(
        datetime.combine(end_date + timedelta(days=1), time.min),
        current_timezone,
    )

    range_days = (end_date - start_date).days + 1
    previous_start_date = start_date - timedelta(days=range_days)
    previous_start_datetime = timezone.make_aware(
        datetime.combine(previous_start_date, time.min),
        current_timezone,
    )

    return {
        "range_start_date": start_date,
        "range_end_date": end_date,
        "filter_start_value": start_value,
        "filter_end_value": end_value,
        "date_filter_error": error,
        "date_range_label": f"{start_date:%b %d, %Y} – {end_date:%b %d, %Y}",
        "date_query": urlencode({
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
        }),
        "max_report_date": today.isoformat(),
        "range_days": range_days,
        "start_datetime": start_datetime,
        "end_datetime_exclusive": end_datetime_exclusive,
        "previous_start_datetime": previous_start_datetime,
    }


def _datetime_range(queryset, field_name, date_range):
    """Apply index-friendly inclusive calendar-date filtering to DateTime fields."""
    return queryset.filter(**{
        f"{field_name}__gte": date_range["start_datetime"],
        f"{field_name}__lt": date_range["end_datetime_exclusive"],
    })


def _date_range(queryset, field_name, date_range):
    """Apply an inclusive range to DateField values."""
    return queryset.filter(**{
        f"{field_name}__gte": date_range["range_start_date"],
        f"{field_name}__lte": date_range["range_end_date"],
    })


def _trend_expression(field_name, range_days):
    """Use daily buckets for short ranges and monthly buckets for long ranges."""
    if range_days <= DAILY_TREND_MAX_DAYS:
        return TruncDate(field_name), "Daily"
    return TruncMonth(field_name), "Monthly"


def _public_date_context(date_range):
    """Return only template-safe date-range values."""
    return {
        "range_start_date": date_range["range_start_date"],
        "range_end_date": date_range["range_end_date"],
        "filter_start_value": date_range["filter_start_value"],
        "filter_end_value": date_range["filter_end_value"],
        "date_filter_error": date_range["date_filter_error"],
        "date_range_label": date_range["date_range_label"],
        "date_query": date_range["date_query"],
        "max_report_date": date_range["max_report_date"],
        "range_days": date_range["range_days"],
    }


@require_permission("reports", "view")
def index(request):
    """Main reports dashboard with overview charts for all modules."""
    date_range = _resolve_date_range(request)
    trend_expression, trend_granularity = _trend_expression(
        "created_at", date_range["range_days"]
    )

    # ========== SALES FORCE METRICS ==========
    sales = _datetime_range(SfSale.objects.all(), "created_at", date_range)
    previous_sales = SfSale.objects.filter(
        created_at__gte=date_range["previous_start_datetime"],
        created_at__lt=date_range["start_datetime"],
    )

    total_sales_count = sales.count()
    total_revenue = sales.aggregate(total=Sum("total_amount"))["total"] or 0
    previous_period_revenue = previous_sales.aggregate(total=Sum("total_amount"))["total"] or 0
    revenue_change = (
        (total_revenue - previous_period_revenue) / previous_period_revenue * 100
        if previous_period_revenue > 0
        else 0
    )

    sales_trend = sales.annotate(period=trend_expression).values("period").annotate(
        total_revenue=Sum("total_amount"),
        count=Count("id"),
    ).order_by("period")

    top_sales_users = sales.filter(assigned_to__isnull=False).values(
        "assigned_to__username"
    ).annotate(
        total_revenue=Sum("total_amount"),
        count=Count("id"),
    ).order_by("-total_revenue")[:5]

    payments = _date_range(SfPayment.objects.all(), "payment_date", date_range)
    total_payments = payments.aggregate(total=Sum("amount"))["total"] or 0

    # ========== PRODUCTION METRICS ==========
    production_orders = _datetime_range(ProdOrder.objects.all(), "created_at", date_range)
    total_prod_orders = production_orders.count()
    prod_by_status = production_orders.values("status__name").annotate(
        count=Count("id")
    ).order_by("-count")

    recent_timeline = _datetime_range(
        ProdTimeline.objects.select_related("prod_order", "status", "created_by"),
        "created_at",
        date_range,
    ).order_by("-created_at")[:10]

    prod_trend = production_orders.annotate(period=trend_expression).values("period").annotate(
        count=Count("id")
    ).order_by("period")

    # ========== SOCIAL LEADS METRICS ==========
    leads = _datetime_range(SocialLeadsLead.objects.all(), "created_at", date_range)
    total_leads = leads.count()
    leads_by_status = leads.values("status").annotate(count=Count("id")).order_by("-count")
    leads_by_source = leads.values("source").annotate(count=Count("id")).order_by("-count")
    converted_leads = leads.filter(status="converted").count()
    conversion_rate = (converted_leads / total_leads * 100) if total_leads > 0 else 0
    leads_trend = leads.annotate(period=trend_expression).values("period").annotate(
        count=Count("id")
    ).order_by("period")

    # ========== INVENTORY METRICS ==========
    inventory_items = _datetime_range(InvItem.objects.all(), "created_at", date_range)
    total_items = inventory_items.count()
    total_quantity = inventory_items.aggregate(total=Sum("quantity"))["total"] or 0
    items_by_type = inventory_items.values("item_type").annotate(
        count=Count("id"),
        total_qty=Sum("quantity"),
    ).order_by("-count")
    low_stock_items = inventory_items.filter(item_type="consumable").filter(
        Q(quantity__lte=F("min_quantity")) | Q(quantity__lt=10)
    ).count()
    items_by_status = inventory_items.values("status").annotate(
        count=Count("id")
    ).order_by("-count")

    recent_transactions = _datetime_range(
        InvTransaction.objects.select_related("item", "performed_by"),
        "created_at",
        date_range,
    ).order_by("-created_at")[:10]

    active_checkouts = _datetime_range(
        InvCheckout.objects.filter(actual_return__isnull=True),
        "checked_out_at",
        date_range,
    ).count()

    inventory_value = inventory_items.filter(purchase_price__isnull=False).aggregate(
        total=Sum(F("purchase_price") * F("quantity"))
    )["total"] or 0

    context = {
        **_public_date_context(date_range),
        "trend_granularity": trend_granularity,
        # Sales Force
        "total_sales_count": total_sales_count,
        "total_revenue": round(total_revenue, 2),
        "previous_period_revenue": round(previous_period_revenue, 2),
        "revenue_change": round(revenue_change, 1),
        "sales_trend": list(sales_trend),
        "top_sales_users": list(top_sales_users),
        "total_payments": round(total_payments, 2),
        # Production
        "total_prod_orders": total_prod_orders,
        "prod_by_status": list(prod_by_status),
        "recent_timeline": recent_timeline,
        "prod_trend": list(prod_trend),
        # Social Leads
        "total_leads": total_leads,
        "leads_by_status": list(leads_by_status),
        "leads_by_source": list(leads_by_source),
        "converted_leads": converted_leads,
        "conversion_rate": round(conversion_rate, 1),
        "leads_trend": list(leads_trend),
        # Inventory
        "total_items": total_items,
        "total_quantity": total_quantity,
        "items_by_type": list(items_by_type),
        "low_stock_items": low_stock_items,
        "items_by_status": list(items_by_status),
        "recent_transactions": recent_transactions,
        "active_checkouts": active_checkouts,
        "inventory_value": round(inventory_value, 2),
    }

    return render(request, "modules/reports/index.html", context)


@require_permission("reports", "view")
def sales_force_report(request):
    """Detailed sales force report."""
    date_range = _resolve_date_range(request)
    trend_expression, trend_granularity = _trend_expression(
        "created_at", date_range["range_days"]
    )

    sales = _datetime_range(SfSale.objects.all(), "created_at", date_range)
    payments = _date_range(SfPayment.objects.all(), "payment_date", date_range)

    sales_over_time = sales.annotate(period=trend_expression).values("period").annotate(
        total_revenue=Sum("total_amount"),
        count=Count("id"),
    ).order_by("period")

    # Sales Orders table (replacing Top Customers)
    sales_orders = sales.select_related("customer", "status").order_by("-created_at")[:50]

    sales_by_status = sales.values("status__name").annotate(
        count=Count("id"),
        total_revenue=Sum("total_amount"),
    ).order_by("-count")

    if date_range["range_days"] <= DAILY_TREND_MAX_DAYS:
        payments_over_time = payments.annotate(period=F("payment_date")).values("period")
    else:
        payments_over_time = payments.annotate(period=TruncMonth("payment_date")).values("period")
    payments_over_time = payments_over_time.annotate(
        total_amount=Sum("amount"),
        count=Count("id"),
    ).order_by("period")

    payments_by_method = payments.values("payment_method").annotate(
        total_amount=Sum("amount"),
        count=Count("id"),
    ).order_by("-total_amount")

    sales_summary = sales.aggregate(
        total_revenue=Sum("total_amount"),
        total_sales=Count("id"),
    )
    payment_summary = payments.aggregate(
        total_collected=Sum("amount"),
        total_payments=Count("id"),
    )

    context = {
        **_public_date_context(date_range),
        "module_name": "Sales Force",
        "trend_granularity": trend_granularity,
        "sales_over_time": list(sales_over_time),
        "sales_orders": list(sales_orders),
        "sales_by_status": list(sales_by_status),
        "payments_over_time": list(payments_over_time),
        "payments_by_method": list(payments_by_method),
        "sales_total_revenue": round(sales_summary["total_revenue"] or 0, 2),
        "sales_total_count": sales_summary["total_sales"] or 0,
        "payment_total_collected": round(payment_summary["total_collected"] or 0, 2),
        "payment_total_count": payment_summary["total_payments"] or 0,
    }

    return render(request, "modules/reports/sales_force_detail.html", context)


@require_permission("reports", "view")
def production_report(request):
    """Detailed production report."""
    date_range = _resolve_date_range(request)
    trend_expression, trend_granularity = _trend_expression(
        "created_at", date_range["range_days"]
    )

    production_orders = _datetime_range(ProdOrder.objects.all(), "created_at", date_range)
    timeline_entries = _datetime_range(ProdTimeline.objects.all(), "created_at", date_range)

    prod_over_time = production_orders.annotate(period=trend_expression).values("period").annotate(
        count=Count("id")
    ).order_by("period")

    prod_by_status = production_orders.values("status__name").annotate(
        count=Count("id")
    ).order_by("-count")

    timeline_activity = timeline_entries.values("status__name").annotate(
        count=Count("id")
    ).order_by("-count")

    recent_timeline = _datetime_range(
        ProdTimeline.objects.select_related(
            "prod_order", "status", "created_by", "prod_order__sale"
        ),
        "created_at",
        date_range,
    ).order_by("-created_at")[:20]

    context = {
        **_public_date_context(date_range),
        "module_name": "Production",
        "trend_granularity": trend_granularity,
        "prod_over_time": list(prod_over_time),
        "prod_by_status": list(prod_by_status),
        "timeline_activity": list(timeline_activity),
        "recent_timeline": recent_timeline,
        "production_order_count": production_orders.count(),
        "production_activity_count": timeline_entries.count(),
    }

    return render(request, "modules/reports/production_detail.html", context)


@require_permission("reports", "view")
def social_leads_report(request):
    """Detailed social leads report."""
    date_range = _resolve_date_range(request)
    trend_expression, trend_granularity = _trend_expression(
        "created_at", date_range["range_days"]
    )

    leads = _datetime_range(SocialLeadsLead.objects.all(), "created_at", date_range)

    leads_over_time = leads.annotate(period=trend_expression).values("period").annotate(
        count=Count("id")
    ).order_by("period")
    leads_by_status = leads.values("status").annotate(count=Count("id")).order_by("-count")
    leads_by_source = leads.values("source").annotate(count=Count("id")).order_by("-count")

    total = leads.count()
    contacted = leads.filter(
        status__in=["contacted", "interested", "follow_up", "converted"]
    ).count()
    interested = leads.filter(status__in=["interested", "follow_up", "converted"]).count()
    converted = leads.filter(status="converted").count()

    leads_by_user = leads.filter(assigned_to__isnull=False).values(
        "assigned_to__username"
    ).annotate(
        count=Count("id"),
        converted=Count("id", filter=Q(status="converted")),
    ).order_by("-count")

    context = {
        **_public_date_context(date_range),
        "module_name": "Social Leads",
        "trend_granularity": trend_granularity,
        "leads_over_time": list(leads_over_time),
        "leads_by_status": list(leads_by_status),
        "leads_by_source": list(leads_by_source),
        "funnel": {
            "total": total,
            "contacted": contacted,
            "interested": interested,
            "converted": converted,
        },
        "leads_by_user": list(leads_by_user),
        "lead_conversion_rate": round((converted / total * 100) if total else 0, 1),
    }

    return render(request, "modules/reports/social_leads_detail.html", context)


@require_permission("reports", "view")
def inventory_report(request):
    """Detailed inventory report."""
    date_range = _resolve_date_range(request)
    trend_expression, trend_granularity = _trend_expression(
        "created_at", date_range["range_days"]
    )

    inventory_items = _datetime_range(InvItem.objects.all(), "created_at", date_range)
    transactions = _datetime_range(InvTransaction.objects.all(), "created_at", date_range)

    items_by_category = inventory_items.values("category__name").annotate(
        count=Count("id"),
        total_qty=Sum("quantity"),
    ).order_by("-count")
    items_by_type = inventory_items.values("item_type").annotate(
        count=Count("id"),
        total_qty=Sum("quantity"),
    ).order_by("-count")
    items_by_status = inventory_items.values("status").annotate(
        count=Count("id")
    ).order_by("-count")
    items_by_condition = inventory_items.values("condition").annotate(
        count=Count("id")
    ).order_by("-count")

    transactions_by_type = transactions.values("transaction_type").annotate(
        count=Count("id"),
        total_change=Sum("quantity_change"),
    ).order_by("-count")
    transactions_over_time = transactions.annotate(period=trend_expression).values(
        "period"
    ).annotate(
        count=Count("id"),
        total_change=Sum("quantity_change"),
    ).order_by("period")

    # Item usage table for consumable items
    consumable_items = InvItem.objects.filter(item_type="consumable")
    item_usage_data = []
    for item in consumable_items:
        usage_transactions = InvTransaction.objects.filter(
            item=item,
            transaction_type="usage",
            created_at__gte=date_range["start_datetime"],
            created_at__lt=date_range["end_datetime_exclusive"],
        )
        total_used = abs(usage_transactions.aggregate(total=Sum("quantity_change"))["total"] or 0)
        if total_used > 0 or item.quantity > 0:
            item_usage_data.append({
                "item_id": item.item_id,
                "name": item.name,
                "category_name": item.category.name if item.category else "Uncategorised",
                "initial_quantity": item.quantity + total_used,
                "used_quantity": total_used,
                "remaining_quantity": item.quantity,
            })
    item_usage_data.sort(key=lambda x: x["used_quantity"], reverse=True)

    low_stock_items = inventory_items.filter(item_type="consumable").filter(
        Q(quantity__lte=F("min_quantity")) | Q(quantity__lt=10)
    ).select_related("category").order_by("quantity")[:15]

    active_checkouts = _datetime_range(
        InvCheckout.objects.filter(actual_return__isnull=True).select_related(
            "item", "checked_out_by"
        ),
        "checked_out_at",
        date_range,
    ).order_by("-checked_out_at")[:15]

    inventory_value_by_category = inventory_items.filter(
        purchase_price__isnull=False
    ).values("category__name").annotate(
        total_value=Sum(F("purchase_price") * F("quantity"))
    ).order_by("-total_value")

    inventory_summary = inventory_items.aggregate(
        total_items=Count("id"),
        total_quantity=Sum("quantity"),
        total_value=Sum(F("purchase_price") * F("quantity")),
    )

    context = {
        **_public_date_context(date_range),
        "module_name": "Inventory",
        "trend_granularity": trend_granularity,
        "items_by_category": list(items_by_category),
        "items_by_type": list(items_by_type),
        "items_by_status": list(items_by_status),
        "items_by_condition": list(items_by_condition),
        "transactions_by_type": list(transactions_by_type),
        "transactions_over_time": list(transactions_over_time),
        "item_usage_data": item_usage_data,
        "low_stock_items": low_stock_items,
        "active_checkouts": active_checkouts,
        "inventory_value_by_category": list(inventory_value_by_category),
        "inventory_item_count": inventory_summary["total_items"] or 0,
        "inventory_total_quantity": inventory_summary["total_quantity"] or 0,
        "inventory_total_value": round(inventory_summary["total_value"] or 0, 2),
        "inventory_transaction_count": transactions.count(),
    }

    return render(request, "modules/reports/inventory_detail.html", context)
