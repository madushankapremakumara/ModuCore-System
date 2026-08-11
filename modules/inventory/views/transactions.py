"""
modules/inventory/views/transactions.py

Stock-movement log for "consumable" items (see InvTransaction in
models.py). This is the consumable equivalent of checkouts.py for
portable items — the item type decides which of these two workflows
applies (see items.py item_add/item_edit for where that's enforced).
"""
from django.shortcuts import render, redirect
from django.contrib import messages

from core.decorators import require_permission
from core.audit import log_action
from core.pagination import paginate
from modules.inventory.models import InvItem, InvTransaction, InvLocation
from modules.inventory.location_service import change_item_location

# How many recent rows feed the client-side "location history" modal on this
# page. That modal filters the array in JS per item, so it needs more than the
# current page's rows — but it doesn't need the entire table either.
LOCATION_LOG_ROWS = 200


@require_permission("inventory", "view")
def transactions(request):
    """
    Transaction history, optionally filtered to one item and/or one
    transaction type via query string. The table itself is paginated
    (see core/pagination.py); `location_log` is a separate, larger slice
    that backs the JS-driven location-history modal, which needs rows
    beyond the page currently on screen.
    """
    item_filter = request.GET.get("item")
    type_filter = request.GET.get("type")

    qs = InvTransaction.objects.select_related("item", "performed_by")
    if item_filter:
        qs = qs.filter(item_id=item_filter)
    if type_filter:
        qs = qs.filter(transaction_type=type_filter)

    # Populates the "Item" filter dropdown — only consumables have
    # transactions, so fixed/portable items are excluded here.
    consumables = InvItem.objects.filter(item_type="consumable").order_by("item_id")

    return render(request, "modules/inventory/logs.html", {
        "transactions": paginate(request, qs),
        "location_log": qs[:LOCATION_LOG_ROWS],
        "consumables":  consumables,
        "item_filter":  int(item_filter) if item_filter else None,
        "type_filter":  type_filter,
        "locations": InvLocation.objects.order_by("name"),
    })


@require_permission("inventory", "edit")
def transaction_add(request):
    """
    Record a manual stock movement (used from both the item_detail page's
    "Record Transaction" form and the transactions page's own modal).

    Sign convention: the person always enters a positive quantity in the
    form; this view decides the direction based on `transaction_type`:
      - "usage"                -> always subtracted (change is forced negative)
      - "restock"/"adjustment" -> always added (change is forced positive)
    This means there's currently no way to submit a *negative* adjustment
    (e.g. "found 3 fewer than expected during a stock count") through this
    endpoint — if that's needed, the type list / sign logic here would
    need to be extended (e.g. a separate "adjustment_down" type, or a
    signed quantity field instead of `abs()`).

    Stock can never go negative — if the requested change would drop
    quantity below 0, the whole operation is rejected before touching the
    database (no item update, no transaction row).
    """
    item_id = request.POST.get("item_id")
    qty     = request.POST.get("quantity")
    tx_type = request.POST.get("transaction_type")
    ref     = request.POST.get("reference", "").strip()
    notes   = request.POST.get("notes", "").strip()
    location = request.POST.get("location", "").strip()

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
        # Update the item's live quantity AND write an immutable history
        # row in the same request — quantity_after is a snapshot, so the
        # full stock history can always be reconstructed even if this
        # item's `quantity` field is later changed by some other path.
        item.quantity = new_qty
        item.save(update_fields=["quantity", "updated_at"])
        if location and location != item.location:
            item, _ = change_item_location(item, location, request.user, "Changed from Logs tab")
        InvTransaction.objects.create(
            item=item, quantity_change=change, transaction_type=tx_type,
            quantity_after=new_qty, reference=ref, notes=notes, location=location or item.location,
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
