"""
modules/social_leads/templatetags/sl_tags.py
Template tags for the Social Leads module.

Fixes applied:
  - Added `replace` filter (was used in all templates but never defined)
  - Added `tojson` filter (was used in dashboard/my_stats for Chart.js but never defined)
"""
import json

from django import template
from django.utils.safestring import mark_safe

register = template.Library()


# ── FIX 1: replace filter ────────────────────────────────────────────────────
# All templates use {{ lead.source|replace:"_"|"-" }} to format badge labels.
# Django has no built-in replace filter — this was silently breaking every badge.
@register.filter
def replace(value, arg):
    """
    Replace occurrences of `arg` in `value` with a space (default).
    Chain with another replace call or |title for full formatting.

    Usage in template:
        {{ lead.source|replace:"_"|title }}   →  "Meta Ads"
        {{ lead.status|replace:"_"|title }}   →  "Follow Up"
    """
    try:
        return str(value).replace(arg, " ")
    except (ValueError, TypeError):
        return value


# ── FIX 2: tojson filter ─────────────────────────────────────────────────────
# dashboard.html and my_stats.html pass data to Chart.js via:
#   const srcData = {{ by_source | tojson }};
# `tojson` is Jinja2-only. Without this, Chart.js receives a raw Python repr
# string and all charts are blank / throw JS syntax errors.
@register.filter
def tojson(value):
    """
    Serialize `value` to a JSON string, marked safe for inline <script> use.

    Usage:
        const data = {{ by_source|tojson }};
    """
    return mark_safe(json.dumps(value, default=str))


# ── Existing filters (unchanged) ─────────────────────────────────────────────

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
    """Return a colour class name based on lead status."""
    status_colors = {
        'new':        'info',
        'contacted':  'primary',
        'interested': 'success',
        'follow_up':  'warning',
        'converted':  'success',
        'lost':       'danger',
    }
    return status_colors.get(status, 'secondary')


@register.simple_tag
def pct_of(part, total):
    """Return percentage clamped 0–100."""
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
