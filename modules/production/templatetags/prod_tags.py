"""
modules/production/templatetags/prod_tags.py
Template tags for the Production module.
"""
from django import template

register = template.Library()


@register.filter
def replace_string(value, args):
    """
    Replace occurrences of a substring in a string.
    Usage: {{ value|replace_string:"old,new" }}
    """
    try:
        old, new = args.split(',', 1)
        return str(value).replace(old, new)
    except (ValueError, TypeError):
        return value


@register.filter
def get_item(dictionary, key):
    """
    Get an item from a dictionary by key.
    Usage: {{ my_dict|get_item:key }}
    """
    if dictionary is None:
        return ''
    try:
        return dictionary.get(key, '')
    except (AttributeError, TypeError):
        return ''


@register.filter
def split(value, arg):
    """
    Split a string by the given separator.
    Usage: {{ value|split:"," }}
    """
    try:
        return str(value).split(arg)
    except (ValueError, TypeError):
        return []


@register.filter
def trim(value):
    """
    Strip whitespace from a string.
    Usage: {{ value|trim }}
    """
    try:
        return str(value).strip()
    except (ValueError, TypeError):
        return value
