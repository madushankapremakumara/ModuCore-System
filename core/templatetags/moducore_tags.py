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
