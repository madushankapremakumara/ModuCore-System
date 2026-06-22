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

@register.filter
def replace(value, arg):
    """Replace all occurrences of first char in arg with second char. Usage: {{ value|replace:"_, " }} or {{ value|replace:"_-" }}"""
    try:
        if ',' in arg:
            old, new = arg.split(",", 1)
        elif len(arg) >= 2:
            old, new = arg[0], arg[1:]
        else:
            return value
        return str(value).replace(old, new)
    except (ValueError, AttributeError):
        return value
