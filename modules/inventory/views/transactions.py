"""
modules/inventory/views/transactions.py
"""
from django.shortcuts import render, redirect
from django.contrib import messages

from core.decorators import require_permission
from core.audit import log_action
from modules.inventory.models import InvItem, InvTransaction


@require_permission("inventory", "view")
def transactions(request):
    item_filter = request.GET.get("item")
    type_filter = request.GET.get("type")

    qs = InvTransaction.objects.select_related("item", "performed_by")
    if item_filter:
        qs = qs.filter(item_id=item_filter)
    if type_filter:
        qs = qs.filter(transaction_type=type_filter)
    qs = qs[:200]

    consumables = InvItem.objects.filter(item_type="consumable").order_by("item_id")

    return render(request, "modules/inventory/transactions.html", {
        "transactions": qs,
        "consumables":  consumables,
        "item_filter":  int(item_filter) if item_filter else None,
        "type_filter":  type_filter,
    })


@require_permission("inventory", "edit")
def transaction_add(request):
    item_id = request.POST.get("item_id")
    qty     = request.POST.get("quantity")
    tx_type = request.POST.get("transaction_type")
    ref     = request.POST.get("reference", "").strip()
    notes   = request.POST.get("notes", "").strip()

    if not item_id or not qty or not tx_type:
        messages.error(request, "Item, quantity, and type are required.")
        return redirect("inv_transactions")

    qty = int(qty)
    change = -abs(qty) if tx_type == "usage" else abs(qty)

    item = InvItem.objects.filter(pk=item_id).first()
    if not item:
        messages.error(request, "Item not found.")
        return redirect("inv_transactions")

    new_qty = item.quantity + change
    if new_qty < 0:
        messages.error(request, "Insufficient stock.")
        return redirect("inv_transactions")

    try:
        item.quantity = new_qty
        item.save(update_fields=["quantity", "updated_at"])
        InvTransaction.objects.create(
            item=item, quantity_change=change, transaction_type=tx_type,
            quantity_after=new_qty, reference=ref, notes=notes,
            performed_by=request.user,
        )
        
        # Log the transaction for audit purposes
        log_action(
            request.user.id, request.user.username, "inventory.transaction.add",
            target=f"item:{item.item_id}",
            detail=f"{tx_type.capitalize()} transaction: {abs(change)} units of '{item.name}' (new qty: {new_qty})",
            ip=getattr(request, "client_ip", None)
        )
        
        messages.success(request, "Transaction recorded.")
    except Exception as e:
        messages.error(request, f"Error: {e}")
    return redirect("inv_transactions")
