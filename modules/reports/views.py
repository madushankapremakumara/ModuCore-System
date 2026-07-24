"""
modules/reports/views.py
Reports dashboard and detailed reports for sales_force, production, social_leads, and inventory.
"""
from django.shortcuts import render
from django.db.models import Sum, Count, Avg, Q, F
from django.db.models.functions import TruncMonth, TruncDate
from django.utils import timezone
from datetime import timedelta
from core.decorators import require_permission

# Import models from other modules
from modules.sales_force.models import SfSale, SfPayment, SfCustomer
from modules.production.models import ProdOrder, ProdStatus, ProdTimeline
from modules.social_leads.models import SocialLeadsLead
from modules.inventory.models import InvItem, InvTransaction, InvCheckout


@require_permission("reports", "view")
def index(request):
    """Main reports dashboard with overview charts for all modules."""
    now = timezone.now()
    current_month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    last_month_start = (current_month_start - timedelta(days=1)).replace(day=1)
    thirty_days_ago = now - timedelta(days=30)
    
    # ========== SALES_FORCE METRICS ==========
    # Total sales and revenue
    total_sales_count = SfSale.objects.count()
    total_revenue = SfSale.objects.aggregate(total=Sum('total_amount'))['total'] or 0
    
    # This month's sales
    sales_this_month = SfSale.objects.filter(created_at__gte=current_month_start)
    revenue_this_month = sales_this_month.aggregate(total=Sum('total_amount'))['total'] or 0
    count_this_month = sales_this_month.count()
    
    # Last month's sales for comparison
    sales_last_month = SfSale.objects.filter(
        created_at__gte=last_month_start, 
        created_at__lt=current_month_start
    )
    revenue_last_month = sales_last_month.aggregate(total=Sum('total_amount'))['total'] or 0
    
    # Sales trend (last 6 months)
    sales_trend = SfSale.objects.annotate(
        month=TruncMonth('created_at')
    ).filter(
        created_at__gte=now - timedelta(days=180)
    ).values('month').annotate(
        total_revenue=Sum('total_amount'),
        count=Count('id')
    ).order_by('month')
    
    # Top sales by assigned user
    top_sales_users = SfSale.objects.filter(assigned_to__isnull=False).values(
        'assigned_to__username'
    ).annotate(
        total_revenue=Sum('total_amount'),
        count=Count('id')
    ).order_by('-total_revenue')[:5]
    
    # Payment collection
    total_payments = SfPayment.objects.aggregate(total=Sum('amount'))['total'] or 0
    payments_this_month = SfPayment.objects.filter(payment_date__gte=current_month_start).aggregate(
        total=Sum('amount')
    )['total'] or 0
    
    # ========== PRODUCTION METRICS ==========
    total_prod_orders = ProdOrder.objects.count()
    
    # Production orders by status
    prod_by_status = ProdOrder.objects.values('status__name').annotate(
        count=Count('id')
    ).order_by('-count')
    
    # Recent production activity
    recent_timeline = ProdTimeline.objects.select_related(
        'prod_order', 'status', 'created_by'
    ).order_by('-created_at')[:10]
    
    # Production trend (orders created per month)
    prod_trend = ProdOrder.objects.annotate(
        month=TruncMonth('created_at')
    ).filter(
        created_at__gte=now - timedelta(days=180)
    ).values('month').annotate(
        count=Count('id')
    ).order_by('month')
    
    # ========== SOCIAL_LEADS METRICS ==========
    total_leads = SocialLeadsLead.objects.count()
    leads_this_month = SocialLeadsLead.objects.filter(created_at__gte=current_month_start).count()
    
    # Leads by status
    leads_by_status = SocialLeadsLead.objects.values('status').annotate(
        count=Count('id')
    ).order_by('-count')
    
    # Leads by source
    leads_by_source = SocialLeadsLead.objects.values('source').annotate(
        count=Count('id')
    ).order_by('-count')
    
    # Conversion rate (converted / total)
    converted_leads = SocialLeadsLead.objects.filter(status='converted').count()
    conversion_rate = (converted_leads / total_leads * 100) if total_leads > 0 else 0
    
    # Leads trend
    leads_trend = SocialLeadsLead.objects.annotate(
        month=TruncMonth('created_at')
    ).filter(
        created_at__gte=now - timedelta(days=180)
    ).values('month').annotate(
        count=Count('id')
    ).order_by('month')
    
    # ========== INVENTORY METRICS ==========
    total_items = InvItem.objects.count()
    total_quantity = InvItem.objects.aggregate(total=Sum('quantity'))['total'] or 0
    
    # Items by type
    items_by_type = InvItem.objects.values('item_type').annotate(
        count=Count('id'),
        total_qty=Sum('quantity')
    ).order_by('-count')
    
    # Low stock items
    low_stock_items = InvItem.objects.filter(
        item_type='consumable'
    ).filter(
        Q(quantity__lte=F('min_quantity')) | Q(quantity__lt=10)
    ).count()
    
    # Items by status
    items_by_status = InvItem.objects.values('status').annotate(
        count=Count('id')
    ).order_by('-count')
    
    # Recent transactions
    recent_transactions = InvTransaction.objects.select_related(
        'item', 'performed_by'
    ).order_by('-created_at')[:10]
    
    # Checkouts currently out
    active_checkouts = InvCheckout.objects.filter(actual_return__isnull=True).count()
    
    # Inventory value (sum of purchase_price * quantity)
    inventory_value = InvItem.objects.filter(
        purchase_price__isnull=False
    ).aggregate(
        total=Sum(F('purchase_price') * F('quantity'))
    )['total'] or 0
    
    context = {
        # Sales Force
        'total_sales_count': total_sales_count,
        'total_revenue': round(total_revenue, 2),
        'revenue_this_month': round(revenue_this_month, 2),
        'sales_count_this_month': count_this_month,
        'revenue_last_month': round(revenue_last_month, 2),
        'revenue_change': round(((revenue_this_month - revenue_last_month) / revenue_last_month * 100) if revenue_last_month > 0 else 0, 1),
        'sales_trend': list(sales_trend),
        'top_sales_users': list(top_sales_users),
        'total_payments': round(total_payments, 2),
        'payments_this_month': round(payments_this_month, 2),
        
        # Production
        'total_prod_orders': total_prod_orders,
        'prod_by_status': list(prod_by_status),
        'recent_timeline': recent_timeline,
        'prod_trend': list(prod_trend),
        
        # Social Leads
        'total_leads': total_leads,
        'leads_this_month': leads_this_month,
        'leads_by_status': list(leads_by_status),
        'leads_by_source': list(leads_by_source),
        'converted_leads': converted_leads,
        'conversion_rate': round(conversion_rate, 1),
        'leads_trend': list(leads_trend),
        
        # Inventory
        'total_items': total_items,
        'total_quantity': total_quantity,
        'items_by_type': list(items_by_type),
        'low_stock_items': low_stock_items,
        'items_by_status': list(items_by_status),
        'recent_transactions': recent_transactions,
        'active_checkouts': active_checkouts,
        'inventory_value': round(inventory_value, 2),
    }
    
    return render(request, "modules/reports/index.html", context)


@require_permission("reports", "view")
def sales_force_report(request):
    """Detailed sales force report."""
    now = timezone.now()
    
    # Get date filter from request
    days_filter = int(request.GET.get('days', 90))
    start_date = now - timedelta(days=days_filter)
    
    # Sales over time (daily)
    sales_over_time = SfSale.objects.annotate(
        date=TruncDate('created_at')
    ).filter(
        created_at__gte=start_date
    ).values('date').annotate(
        total_revenue=Sum('total_amount'),
        count=Count('id')
    ).order_by('date')
    
    # Sales by customer
    sales_by_customer = SfSale.objects.filter(
        customer__isnull=False, created_at__gte=start_date
    ).values('customer__name').annotate(
        total_revenue=Sum('total_amount'),
        count=Count('id')
    ).order_by('-total_revenue')[:10]
    
    # Sales by status
    sales_by_status = SfSale.objects.filter(
        created_at__gte=start_date
    ).values('status__name').annotate(
        count=Count('id'),
        total_revenue=Sum('total_amount')
    ).order_by('-count')
    
    # Payments over time (by date, not TruncDate due to SQLite issues)
    payments_over_time = SfPayment.objects.filter(
        payment_date__gte=start_date
    ).values('payment_date').annotate(
        total_amount=Sum('amount'),
        count=Count('id')
    ).order_by('payment_date')
    
    # Payment methods breakdown
    payments_by_method = SfPayment.objects.filter(
        payment_date__gte=start_date
    ).values('payment_method').annotate(
        total_amount=Sum('amount'),
        count=Count('id')
    ).order_by('-total_amount')
    
    context = {
        'module_name': 'Sales Force',
        'days_filter': days_filter,
        'sales_over_time': list(sales_over_time),
        'sales_by_customer': list(sales_by_customer),
        'sales_by_status': list(sales_by_status),
        'payments_over_time': list(payments_over_time),
        'payments_by_method': list(payments_by_method),
    }
    
    return render(request, "modules/reports/sales_force_detail.html", context)


@require_permission("reports", "view")
def production_report(request):
    """Detailed production report."""
    now = timezone.now()
    days_filter = int(request.GET.get('days', 90))
    start_date = now - timedelta(days=days_filter)
    
    # Production orders over time
    prod_over_time = ProdOrder.objects.annotate(
        date=TruncDate('created_at')
    ).filter(
        created_at__gte=start_date
    ).values('date').annotate(
        count=Count('id')
    ).order_by('date')
    
    # Status distribution
    prod_by_status = ProdOrder.objects.values('status__name').annotate(
        count=Count('id')
    ).order_by('-count')
    
    # Timeline activity (status changes)
    timeline_activity = ProdTimeline.objects.filter(
        created_at__gte=start_date
    ).values('status__name').annotate(
        count=Count('id')
    ).order_by('-count')
    
    # Recent timeline entries
    recent_timeline = ProdTimeline.objects.select_related(
        'prod_order', 'status', 'created_by', 'prod_order__sale'
    ).filter(
        created_at__gte=start_date
    ).order_by('-created_at')[:20]
    
    context = {
        'module_name': 'Production',
        'days_filter': days_filter,
        'prod_over_time': list(prod_over_time),
        'prod_by_status': list(prod_by_status),
        'timeline_activity': list(timeline_activity),
        'recent_timeline': recent_timeline,
    }
    
    return render(request, "modules/reports/production_detail.html", context)


@require_permission("reports", "view")
def social_leads_report(request):
    """Detailed social leads report."""
    now = timezone.now()
    days_filter = int(request.GET.get('days', 90))
    start_date = now - timedelta(days=days_filter)
    
    # Leads over time
    leads_over_time = SocialLeadsLead.objects.annotate(
        date=TruncDate('created_at')
    ).filter(
        created_at__gte=start_date
    ).values('date').annotate(
        count=Count('id')
    ).order_by('date')
    
    # Leads by status
    leads_by_status = SocialLeadsLead.objects.filter(
        created_at__gte=start_date
    ).values('status').annotate(
        count=Count('id')
    ).order_by('-count')
    
    # Leads by source
    leads_by_source = SocialLeadsLead.objects.filter(
        created_at__gte=start_date
    ).values('source').annotate(
        count=Count('id')
    ).order_by('-count')
    
    # Conversion funnel
    total = SocialLeadsLead.objects.filter(created_at__gte=start_date).count()
    contacted = SocialLeadsLead.objects.filter(
        created_at__gte=start_date, status__in=['contacted', 'interested', 'follow_up', 'converted']
    ).count()
    interested = SocialLeadsLead.objects.filter(
        created_at__gte=start_date, status__in=['interested', 'follow_up', 'converted']
    ).count()
    converted = SocialLeadsLead.objects.filter(
        created_at__gte=start_date, status='converted'
    ).count()
    
    # Leads by assigned user
    leads_by_user = SocialLeadsLead.objects.filter(
        assigned_to__isnull=False, created_at__gte=start_date
    ).values('assigned_to__username').annotate(
        count=Count('id'),
        converted=Count('id', filter=Q(status='converted'))
    ).order_by('-count')
    
    context = {
        'module_name': 'Social Leads',
        'days_filter': days_filter,
        'leads_over_time': list(leads_over_time),
        'leads_by_status': list(leads_by_status),
        'leads_by_source': list(leads_by_source),
        'funnel': {'total': total, 'contacted': contacted, 'interested': interested, 'converted': converted},
        'leads_by_user': list(leads_by_user),
    }
    
    return render(request, "modules/reports/social_leads_detail.html", context)


@require_permission("reports", "view")
def inventory_report(request):
    """Detailed inventory report."""
    now = timezone.now()
    days_filter = int(request.GET.get('days', 90))
    start_date = now - timedelta(days=days_filter)
    
    # Items by category
    items_by_category = InvItem.objects.values('category__name').annotate(
        count=Count('id'),
        total_qty=Sum('quantity')
    ).order_by('-count')
    
    # Items by type
    items_by_type = InvItem.objects.values('item_type').annotate(
        count=Count('id'),
        total_qty=Sum('quantity')
    ).order_by('-count')
    
    # Items by status
    items_by_status = InvItem.objects.values('status').annotate(
        count=Count('id')
    ).order_by('-count')
    
    # Items by condition
    items_by_condition = InvItem.objects.values('condition').annotate(
        count=Count('id')
    ).order_by('-count')
    
    # Transaction types breakdown
    transactions_by_type = InvTransaction.objects.filter(
        created_at__gte=start_date
    ).values('transaction_type').annotate(
        count=Count('id'),
        total_change=Sum('quantity_change')
    ).order_by('-count')
    
    # Transactions over time
    transactions_over_time = InvTransaction.objects.annotate(
        date=TruncDate('created_at')
    ).filter(
        created_at__gte=start_date
    ).values('date').annotate(
        count=Count('id'),
        total_change=Sum('quantity_change')
    ).order_by('date')
    
    # Low stock items detail
    low_stock_items = InvItem.objects.filter(
        item_type='consumable'
    ).filter(
        Q(quantity__lte=F('min_quantity')) | Q(quantity__lt=10)
    ).select_related('category').order_by('quantity')[:15]
    
    # Active checkouts
    active_checkouts = InvCheckout.objects.filter(
        actual_return__isnull=True
    ).select_related('item', 'checked_out_by').order_by('-checked_out_at')[:15]
    
    # Inventory value by category
    inventory_value_by_category = InvItem.objects.filter(
        purchase_price__isnull=False
    ).values('category__name').annotate(
        total_value=Sum(F('purchase_price') * F('quantity'))
    ).order_by('-total_value')
    
    context = {
        'module_name': 'Inventory',
        'days_filter': days_filter,
        'items_by_category': list(items_by_category),
        'items_by_type': list(items_by_type),
        'items_by_status': list(items_by_status),
        'items_by_condition': list(items_by_condition),
        'transactions_by_type': list(transactions_by_type),
        'transactions_over_time': list(transactions_over_time),
        'low_stock_items': low_stock_items,
        'active_checkouts': active_checkouts,
        'inventory_value_by_category': list(inventory_value_by_category),
    }
    
    return render(request, "modules/reports/inventory_detail.html", context)
