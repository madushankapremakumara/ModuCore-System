from django import template
register = template.Library()


@register.simple_tag(takes_context=True)
def querystring(context, page_param="page", page_value=None, **kwargs):
    """
    Rebuild the current request's query string with `page_param` set to
    `page_value`, preserving every other filter/search parameter.

    Used by the shared pagination partial so that clicking a page link keeps
    the active filters in the URL (e.g. ?status=open&q=abc&page=2). Pages with
    two independent lists pass a distinct `page_param` (e.g. "page_pub") so the
    two paginators don't overwrite each other's page number.
    """
    request = context.get("request")
    if request is None:
        return ""
    params = request.GET.copy()
    if page_value is not None:
        params[page_param] = page_value
    for key, value in kwargs.items():
        params[key] = value
    encoded = params.urlencode()
    return f"?{encoded}" if encoded else ""


@register.simple_tag
def elided_pages(page_obj, on_each_side=1, on_ends=1):
    """
    Return the current paginator's elided page range for `page_obj`, e.g.
    [1, '…', 5, 6, 7, '…', 20]. Wraps Paginator.get_elided_page_range(), which
    templates can't call directly because it takes an argument. Compare items
    against `page_obj.paginator.ELLIPSIS` to spot the gaps.
    """
    paginator = page_obj.paginator
    return paginator.get_elided_page_range(
        page_obj.number, on_each_side=on_each_side, on_ends=on_ends
    )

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
def multiply(value, arg):
    """Multiplies the value by the argument."""
    try:
        return float(value) * float(arg)
    except (ValueError, TypeError):
        return 0

@register.filter
def div(value, arg):
    """Divides the value by the argument."""
    try:
        if float(arg) == 0:
            return 0
        return float(value) / float(arg)
    except (ValueError, TypeError):
        return 0


@register.inclusion_tag("core/module_page_header.html", takes_context=True)
def module_page_header(context, title, subtitle, icon, module_slug, create_url=None, list_url=None, create_label="Add", list_label="All Items", extra_actions=None):
    """
    Renders a standardized page header for any module with:
    - Title and subtitle
    - Icon (feather icon name)
    - Optional "Add" button (requires create_url and the module's "create" permission)
    - Optional "All Items" list button
    - Optional extra_actions: a list of {"url", "label", "icon"} dicts rendered
      as secondary buttons (e.g. cross-links between related admin pages)

    Usage in template:
    {% module_page_header "Office Inventory" "Manage and track all assets" "box" "inventory" create_url="inv_item_add" list_url="inv_items" %}
    """
    # `permissions` is injected by core.context_processors (request.moducore_permissions)
    # and mirrors the has_perm filter contract: {module_slug: {actions}}.
    permissions = context.get("permissions") or {}
    can_create = bool(create_url) and "create" in (permissions.get(module_slug) or set())
    return {
        "title": title,
        "subtitle": subtitle,
        "icon": icon,
        "module_slug": module_slug,
        "create_url": create_url,
        "list_url": list_url,
        "create_label": create_label,
        "list_label": list_label,
        "can_create": can_create,
        "extra_actions": [a for a in (extra_actions or []) if a],
    }
