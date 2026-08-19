"""
modules/sales_force/templatetags/sf_tags.py
Template tags for the Sales Force module.
"""
from django import template

register = template.Library()


@register.filter
def currency_fmt(value, decimals=0):
    """Format a number with comma separators: {{ value|currency_fmt }}"""
    try:
        if decimals:
            return f"{float(value):,.{int(decimals)}f}"
        return f"{float(value):,.0f}"
    except (ValueError, TypeError):
        return "0"


@register.filter
def currency_fmt2(value):
    """2dp variant: {{ value|currency_fmt2 }}"""
    try:
        return f"{float(value):,.2f}"
    except (ValueError, TypeError):
        return "0.00"


@register.filter
def qty_fmt(value):
    """Format quantity removing trailing zeros: 1.0 → 1, 1.5 → 1.5"""
    try:
        f = float(value)
        return f"{f:g}"
    except (ValueError, TypeError):
        return str(value)


@register.simple_tag
def pct_of(paid, total):
    """Return payment percentage clamped 0-100."""
    try:
        if float(total) <= 0:
            return 0
        return min(100, max(0, float(paid) / float(total) * 100))
    except (ValueError, TypeError, ZeroDivisionError):
        return 0


@register.filter
def deposit_pct_display(value):
    """Show int if whole number, else float: 50.0 → 50, 33.3 → 33.3"""
    try:
        f = float(value)
        return int(f) if f == int(f) else f
    except (ValueError, TypeError):
        return value


@register.inclusion_tag("modules/sales_force/_page_header.html", takes_context=True)
def sf_page_header(context, title, subtitle=None, icon="briefcase", create_url=None, 
                   create_label="New Sale", extra_actions=None):
    """
    Render a Sales Force page header with optional action buttons.
    
    Usage: {% sf_page_header "Title" "Subtitle" icon="users" create_url="sf_sale_add" %}
    
    Parameters:
        title: Page title (required)
        subtitle: Page subtitle/description (optional)
        icon: Feather icon name (default: "briefcase")
        create_url: URL name for the primary action button (optional)
        create_label: Label for the create button (default: "New Sale")
        extra_actions: List of dicts with 'url', 'label', 'icon' keys (optional)
    """
    request = context.get('request')
    is_manager = getattr(request.user, 'is_manager', False) if request else False
    
    # Filter out None values from extra_actions
    filtered_actions = [a for a in (extra_actions or []) if a]
    
    return {
        'title': title,
        'subtitle': subtitle,
        'icon': icon,
        'create_url': create_url,
        'create_label': create_label,
        'extra_actions': filtered_actions,
        'is_manager': is_manager,
    }
