"""
core/pagination.py

Shared server-side pagination helper for list views. Wraps Django's
Paginator so every module paginates the same way: PAGE_SIZE rows per page
(20 by default, see moducore/settings.py), with graceful handling of bad or
out-of-range ?page= values.

Usage in a view:

    from core.pagination import paginate

    qs = SomeModel.objects.filter(...).order_by(...)
    page_obj = paginate(request, qs)
    return render(request, "...", {"records": page_obj, ...})

The returned Page is iterable, so templates that loop over the queryset need
no change. Render controls with {% include "_pagination.html" with page_obj=records %}.

For a page that shows two independent lists, give each its own page param:

    my_channels     = paginate(request, my_qs,     page_param="page")
    public_channels = paginate(request, public_qs, page_param="page_pub")
"""
from django.conf import settings
from django.core.paginator import Paginator


def paginate(request, queryset, per_page=None, page_param="page"):
    """
    Return a Django Page for `queryset` based on ?<page_param>= in the request.

    `get_page()` clamps invalid input for us: a non-integer page falls back to
    page 1, and an out-of-range page falls back to the last page — so callers
    never have to guard against InvalidPage.
    """
    per_page = per_page or getattr(settings, "PAGE_SIZE", 20)
    paginator = Paginator(queryset, per_page)
    return paginator.get_page(request.GET.get(page_param))
