"""
modules/inventory/views/checkouts.py

Checkout / return workflow for "portable" items (see InvCheckout in
models.py). Not used for "fixed" or "consumable" items — checkout_new
below rejects those.
"""
import datetime

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.utils import timezone

from core.decorators import require_permission
from core.audit import log_action
from core.pagination import paginate
from modules.inventory.models import InvItem, InvCheckout
from modules.inventory.helpers import get_overdue_checkouts


@require_permission("inventory", "view")
def checkouts(request):
    """
    Full checkout list, defaulting to "active only" (?view=active) or
    everything including returned ones (?view=all).

    IMPORTANT: `is_overdue` is computed here in plain Python and attached
    directly to each in-memory checkout object, rather than via a custom
    template filter. An earlier version used a filter (`co.id|in_list:
    overdue_ids`) that broke in production with "Invalid filter: 'in_list'"
    once the custom filter module wasn't picked up — computing it here
    instead means the template only ever does `{% if co.is_overdue %}`,
    which needs no custom template tags/filters at all and can't break
    the same way again.
    """
    view = request.GET.get("view", "active")
    qs = InvCheckout.objects.select_related("item", "checked_out_by", "authorized_by")
    if view == "active":
        qs = qs.filter(actual_return__isnull=True)

    # Overdue = active AND expected_return already passed (see helpers.py).
    # We fetch just the matching IDs into a set, then tag each checkout
    # object on the current page — cheaper than re-running the overdue
    # filter logic once per row while looping in the template.
    page_obj = paginate(request, qs)
    overdue_ids = set(get_overdue_checkouts().values_list("id", flat=True))
    for co in page_obj:
        co.is_overdue = co.id in overdue_ids

    return render(request, "modules/inventory/checkouts.html", {
        "checkouts": page_obj,
        "view":      view,
    })


@require_permission("inventory", "create")
def checkout_new(request):
    """
    Check out a portable item to a user. Called from the "Check Out" form
    on item_detail.html (POST only — there's no separate "new checkout"
    page/GET view).

    `checked_out_by` defaults to the logged-in user if the form didn't
    specify one (e.g. someone checking equipment out for themselves).

    Item status is only flipped to "checked_out" when the checkout
    quantity covers the item's whole on-hand quantity (`item.quantity <=
    qty`) — for items tracked in bulk this means partial checkouts don't
    hide the item from "available" filters.
    """
    item_id     = request.POST.get("item_id")
    qty         = int(request.POST.get("quantity") or 1)
    checked_by  = request.POST.get("checked_out_by") or request.user.id
    purpose     = request.POST.get("purpose", "").strip()
    destination = request.POST.get("destination", "").strip()
    exp_return  = request.POST.get("expected_return") or None
    auth_by     = request.POST.get("authorized_by") or None

    if not item_id:
        messages.error(request, "Item is required.")
        return redirect("inv_items")

    item = InvItem.objects.filter(pk=item_id).first()
    if not item:
        messages.error(request, "Item not found.")
        return redirect("inv_items")
    if item.item_type != "portable":
        # Fixed items never leave the building; consumables are tracked via
        # transactions instead. Only "portable" items go through checkout.
        messages.error(request, "Only portable items can be checked out.")
        return redirect("inv_item_detail", item_id=item_id)

    try:
        co = InvCheckout.objects.create(
            item=item, quantity=qty, checked_out_by_id=checked_by,
            purpose=purpose, destination=destination,
            expected_return=exp_return, authorized_by_id=auth_by,
            created_by=request.user,
        )
        if item.quantity <= qty:
            item.status = "checked_out"
            item.save(update_fields=["status", "updated_at"])
        
        # Log the checkout for audit purposes
        log_action(
            request.user.id, request.user.username, "inventory.checkout.create",
            target=f"checkout:{co.id}",
            detail=f"Checked out '{item.name}' (qty: {qty}) to user ID {checked_by}",
            ip=getattr(request, "client_ip", None)
        )
        
        messages.success(request, f"'{item.name}' checked out successfully.")
    except Exception as e:
        messages.error(request, f"Error: {e}")
    return redirect("inv_item_detail", item_id=item_id)


@require_permission("inventory", "edit")
def checkout_return(request, co_id):
    """
    Process the return of a checked-out item. Guards against double-return
    (if actual_return is already set, bail out with a warning instead of
    overwriting the original return record).

    Side effects on the item itself:
      - status always goes back to "available"
      - condition is updated ONLY if the person recorded a
        returned_condition on the way back in (e.g. flagging it as
        "damaged") — if left blank, the item's existing condition is left
        untouched rather than being reset to some default.
    """
    co = get_object_or_404(InvCheckout, pk=co_id)
    if co.actual_return:
        messages.warning(request, "This item has already been returned.")
        return redirect("inv_checkouts")

    # Default the return date to "today" if the form didn't send one
    # (defensive — the template always includes a date input, but this
    # keeps the view safe if called directly).
    actual_return      = request.POST.get("actual_return") or datetime.date.today().isoformat()
    returned_condition = request.POST.get("returned_condition") or None
    return_notes       = request.POST.get("return_notes", "").strip()

    try:
        co.actual_return      = actual_return
        co.returned_condition = returned_condition
        co.return_notes       = return_notes
        # returned_at is a timestamp (when the return was processed in the
        # system) as opposed to actual_return, which is a date the user
        # picks (could be backdated to when the item was physically
        # dropped off, even if entered into the system later).
        co.returned_at         = timezone.now()
        co.save()

        item = co.item
        item.status = "available"
        if returned_condition:
            item.condition = returned_condition
        item.save(update_fields=["status", "condition", "updated_at"])
        
        # Log the return for audit purposes
        log_action(
            request.user.id, request.user.username, "inventory.checkout.return",
            target=f"checkout:{co.id}",
            detail=f"Returned '{item.name}' (condition: {returned_condition or 'unchanged'})",
            ip=getattr(request, "client_ip", None)
        )

        messages.success(request, f"'{item.name}' marked as returned.")
    except Exception as e:
        messages.error(request, f"Error: {e}")
    return redirect("inv_item_detail", item_id=co.item_id)
