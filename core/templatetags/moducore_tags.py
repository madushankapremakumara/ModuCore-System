from django import template
register = template.Library()

@register.filter
def has_perm(permissions, perm_string):
    try:
        module_slug, action = perm_string.split(".")
        return action in permissions.get(module_slug, set())
    except (ValueError, AttributeError):
        return False

@register.filter
def replace_char(value, args):
    try:
        old, new = args.split(",", 1)
        return str(value).replace(old, new)
    except Exception:
        return value
