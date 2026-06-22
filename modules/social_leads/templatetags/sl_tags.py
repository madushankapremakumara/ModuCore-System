"""
modules/social_leads/templatetags/sl_tags.py
Template tags for the Social Leads module.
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
def status_color_class(status):
    """Return Bootstrap color class based on lead status."""
    status_colors = {
        'new': 'info',
        'contacted': 'primary',
        'interested': 'success',
        'follow_up': 'warning',
        'converted': 'success',
        'lost': 'danger',
    }
    return status_colors.get(status, 'secondary')


@register.simple_tag
def pct_of(part, total):
    """Return percentage clamped 0-100."""
    try:
        if float(total) <= 0:
            return 0
        return min(100, max(0, float(part) / float(total) * 100))
    except (ValueError, TypeError, ZeroDivisionError):
        return 0


@register.filter
def truncate_phone(value, visible=4):
    """Truncate phone number showing only last N digits."""
    try:
        phone = str(value)
        if len(phone) <= visible:
            return phone
        return '*' * (len(phone) - visible) + phone[-visible:]
    except (ValueError, TypeError):
        return value
