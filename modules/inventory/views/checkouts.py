"""
modules/inventory/views/checkouts.py
"""
import datetime

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.utils import timezone

from core.decorators import require_permission
from core.audit import log_action
from modules.inventory.models import InvItem, InvCheckout
from modules.inventory.helpers import get_overdue_checkouts


@require_permission("inventory", "view")
def checkouts(request):
    view = request.GET.get("view", "active")
    qs = InvCheckout.objects.select_related("item", "checked_out_by", "authorized_by")
    if view == "active":
        qs = qs.filter(actual_return__isnull=True)

    overdue_ids = set(get_overdue_checkouts().values_list("id", flat=True))
    checkout_list = list(qs)
    for co in checkout_list:
        co.is_overdue = co.id in overdue_ids

    return render(request, "modules/inventory/checkouts.html", {
        "checkouts": checkout_list,
        "view":      view,
    })


@require_permission("inventory", "create")
def checkout_new(request):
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
    co = get_object_or_404(InvCheckout, pk=co_id)
    if co.actual_return:
        messages.warning(request, "This item has already been returned.")
        return redirect("inv_checkouts")

    actual_return      = request.POST.get("actual_return") or datetime.date.today().isoformat()
    returned_condition = request.POST.get("returned_condition") or None
    return_notes       = request.POST.get("return_notes", "").strip()

    try:
        co.actual_return      = actual_return
        co.returned_condition = returned_condition
        co.return_notes       = return_notes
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
