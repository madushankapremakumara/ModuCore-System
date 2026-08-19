"""
modules/sales_force/templatetags/sf_tags.py
Formatting filters for the Sales Force module.

NOTE: page headers are rendered via the shared {% module_page_header %} tag in
core.templatetags.moducore_tags — this library holds only the module's
number/quantity formatting helpers.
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
