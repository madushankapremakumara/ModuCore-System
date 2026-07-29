"""
modules/inventory/views/items.py

CRUD + listing for InvItem. This is the biggest view file in the module
because item_add/item_edit share the same form template (item_form.html)
but have different behavior — e.g. category/item_type can only be picked
once at creation and are locked afterwards (see _item_form_data and the
"mode" flag passed to the template).
"""
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages

from core.decorators import require_permission
from core.audit import log_action
from core.models import User
from modules.inventory.location_service import change_item_location
from modules.inventory.models import (
    InvItem, InvCategory, InvLocation, ITEM_TYPE_CHOICES, CONDITION_CHOICES, STATUS_CHOICES,
)

# Flat lists of just the choice *values* (e.g. ["fixed", "portable", "consumable"]),
# used to validate incoming form data against — the *_CHOICES tuples imported
# above are (value, label) pairs meant for rendering <select> options.
ITEM_TYPES = [c[0] for c in ITEM_TYPE_CHOICES]
CONDITIONS = [c[0] for c in CONDITION_CHOICES]
STATUSES   = [c[0] for c in STATUS_CHOICES]


@require_permission("inventory", "view")
def items(request):
    """
    Main item list, with optional filtering by category / item_type / status
    via query string (?category=3&type=consumable&status=available).
    Invalid/unknown filter values are silently ignored rather than erroring
    (e.g. `type_filter in ITEM_TYPES` just skips the filter if it doesn't match).
    """
    cat_filter  = request.GET.get("category")
    type_filter = request.GET.get("type")
    stat_filter = request.GET.get("status")

    qs = InvItem.objects.select_related("category", "created_by")
    if cat_filter:
        qs = qs.filter(category_id=cat_filter)
    if type_filter in ITEM_TYPES:
        qs = qs.filter(item_type=type_filter)
    if stat_filter in STATUSES:
        qs = qs.filter(status=stat_filter)

    cats = InvCategory.objects.order_by("name")
    return render(request, "modules/inventory/items.html", {
        "items":       qs,
        "categories":  cats,
        # cast back to int so the template can compare against category.id
        # for the "selected" state on the filter dropdown
        "cat_filter":  int(cat_filter) if cat_filter else None,
        "type_filter": type_filter,
        "stat_filter": stat_filter,
        "item_types":  ITEM_TYPES,
        "locations":   InvLocation.objects.order_by("name"),
    })


def _item_form_data(request):
    """
    Pull + coerce the item form's POST fields into a plain dict, used by
    both item_add and item_edit. Centralizing this avoids the two views
    drifting out of sync on field names/defaults.

    Note: this is NOT a Django Form/ModelForm — validation is done manually
    in the calling views. If this module ever needs more robust validation
    (e.g. proper number-range checks), converting to a ModelForm would be
    the natural next step.
    """
    return {
        "name":           request.POST.get("name", "").strip(),
        "category_id":    request.POST.get("category_id") or None,
        "item_type":      request.POST.get("item_type", "").strip(),
        "description":    request.POST.get("description", "").strip(),
        "quantity":       int(request.POST.get("quantity") or 1),
        "min_quantity":   int(request.POST.get("min_quantity") or 0),
        "unit":           request.POST.get("unit", "pcs").strip() or "pcs",
        "location":       request.POST.get("location", "").strip(),
        "condition":      request.POST.get("condition", "good"),
        "status":         request.POST.get("status", "available"),
        "purchase_date":  request.POST.get("purchase_date") or None,
        "purchase_price": (float(request.POST["purchase_price"])
                            if request.POST.get("purchase_price") else None),
        "notes":          request.POST.get("notes", "").strip(),
    }


@require_permission("inventory", "create")
def item_add(request):
    """
    Create a new item. category_id and item_type are ONLY settable here —
    item_edit below doesn't let you change either afterwards, because:
      - item_id is generated once from category.prefix + item_type
        (see InvItem.generate_item_id), so changing either after the fact
        would make the ID misleading.
      - Switching item_type would also change which behavior applies
        (checkout tracking vs stock tracking), which isn't supported.

    On validation failure, re-renders the same form with the entered
    values preserved (`data` dict) so the user doesn't have to retype
    everything.
    """
    cats = InvCategory.objects.order_by("name")
    if request.method == "POST":
        data = _item_form_data(request)

        errors = []
        if not data["name"]:
            errors.append("Item name is required.")
        if not data["category_id"]:
            errors.append("Category is required.")
        if data["item_type"] not in ITEM_TYPES:
            errors.append("Invalid item type.")

        if errors:
            for e in errors:
                messages.error(request, e)
            return render(request, "modules/inventory/item_form.html", {
                "categories": cats, "item_types": ITEM_TYPES,
                "conditions_choices": CONDITION_CHOICES, "statuses_choices": STATUS_CHOICES,
                "item": data, "mode": "add", "locations": InvLocation.objects.order_by("name"),
            })

        try:
            category = InvCategory.objects.get(pk=data["category_id"])
            new_item_id = InvItem.generate_item_id(category.prefix, data["item_type"])
            new_item = InvItem.objects.create(
                item_id=new_item_id,
                name=data["name"], category=category, item_type=data["item_type"],
                description=data["description"], quantity=data["quantity"],
                min_quantity=data["min_quantity"], unit=data["unit"],
                location=data["location"], condition=data["condition"],
                status=data["status"], purchase_date=data["purchase_date"],
                purchase_price=data["purchase_price"], notes=data["notes"],
                created_by=request.user,
            )
            # Consumables need a starting point in the stock-history log,
            # otherwise the first real usage/restock transaction would have
            # nothing to diff against. This mirrors "initial" in
            # TRANSACTION_TYPE_CHOICES (models.py).
            if new_item.item_type == "consumable":
                from modules.inventory.models import InvTransaction
                InvTransaction.objects.create(
                    item=new_item, quantity_change=data["quantity"],
                    transaction_type="initial", quantity_after=data["quantity"],
                    notes="Initial stock entry", performed_by=request.user,
                )
            if new_item.location:
                from modules.inventory.models import LocationHistory
                LocationHistory.objects.filter(item=new_item, is_current=True).update(is_current=False)
                LocationHistory.objects.create(
                    item=new_item, old_location="", new_location=new_item.location,
                    notes="Initial item location", changed_by=request.user, is_current=True,
                )
            messages.success(request, f"Item '{new_item.item_id} — {new_item.name}' created.")
            
            # Log the item creation for audit purposes
            log_action(
                request.user.id, request.user.username, "inventory.item.create",
                target=f"item:{new_item.item_id}",
                detail=f"Created item '{new_item.name}' ({new_item.item_id}) in category '{category.name}'",
                ip=getattr(request, "client_ip", None)
            )
            
            return redirect("inv_item_detail", item_id=new_item.id)
        except Exception as e:
            messages.error(request, f"Error creating item: {e}")

    return render(request, "modules/inventory/item_form.html", {
        "categories": cats, "item_types": ITEM_TYPES,
        "conditions_choices": CONDITION_CHOICES, "statuses_choices": STATUS_CHOICES,
        "item": {}, "mode": "add", "locations": InvLocation.objects.order_by("name"),
    })


@require_permission("inventory", "view")
def item_detail(request, item_id):
    """
    Single item's page: full details + its history (checkout history for
    portable items, transaction history for consumables — fixed items get
    neither, see item_detail.html). Also feeds the "check out" /
    "record transaction" quick-action forms shown on this page.

    `today` is passed to the template so it can flag an active checkout
    as overdue (expected_return < today) directly in item_detail.html,
    the same way checkouts.py computes is_overdue for the checkouts list.
    """
    import datetime
    item = InvItem.objects.select_related("category").filter(pk=item_id).first()
    if not item:
        messages.error(request, "Item not found.")
        return redirect("inv_items")

    active_co = None
    if item.item_type == "portable":
        history = (
            item.checkouts.select_related("checked_out_by").all()
        )
        # At most one checkout should ever be "active" (actual_return IS NULL)
        # per item at a time — the checkout_new view enforces this by
        # blocking new checkouts on items already marked "checked_out".
        active_co = history.filter(actual_return__isnull=True).first()
    else:
        history = item.transactions.select_related("performed_by").all()

    all_users = User.objects.order_by("username")

    return render(request, "modules/inventory/item_detail.html", {
        "item": item, "history": history, "active_co": active_co,
        "all_users": all_users, "today": datetime.date.today(),
    })


@require_permission("inventory", "edit")
def item_edit(request, item_id):
    """
    Update an existing item's editable fields. Deliberately does NOT touch
    category or item_type — see the docstring on item_add for why those
    are locked after creation.
    """
    item = get_object_or_404(InvItem, pk=item_id)
    cats = InvCategory.objects.order_by("name")
    if request.method == "POST":
        data = _item_form_data(request)
        if not data["name"]:
            messages.error(request, "Item name is required.")
        else:
            try:
                old_location = item.location
                item.name           = data["name"]
                item.description    = data["description"]
                item.quantity       = data["quantity"]
                item.min_quantity   = data["min_quantity"]
                item.unit           = data["unit"]
                item.condition      = data["condition"]
                item.status         = data["status"]
                item.purchase_date  = data["purchase_date"]
                item.purchase_price = data["purchase_price"]
                item.notes          = data["notes"]
                item.save()
<<<<<<< HEAD
                if old_location != data["location"]:
                    change_item_location(item, data["location"], request.user, "Changed from Items tab")
=======
                
                # Log the item edit for audit purposes
                log_action(
                    request.user.id, request.user.username, "inventory.item.edit",
                    target=f"item:{item.item_id}",
                    detail=f"Updated item '{item.name}' ({item.item_id})",
                    ip=getattr(request, "client_ip", None)
                )
                
>>>>>>> dev
                messages.success(request, "Item updated successfully.")
                return redirect("inv_item_detail", item_id=item.id)
            except Exception as e:
                messages.error(request, f"Error: {e}")
    return render(request, "modules/inventory/item_form.html", {
        "categories": cats, "item_types": ITEM_TYPES,
        "conditions_choices": CONDITION_CHOICES, "statuses_choices": STATUS_CHOICES,
        "item": item, "mode": "edit", "locations": InvLocation.objects.order_by("name"),
    })


@require_permission("inventory", "delete")
def item_delete(request, item_id):
    """
    Delete an item outright. NOTE: InvCheckout/InvTransaction both use
    on_delete=CASCADE on their `item` FK, so deleting an item also silently
    deletes its entire checkout/transaction history. If audit history needs
    to survive item deletion in the future, that FK would need to change
    to SET_NULL (with `item` made nullable) instead — this is a deliberate
    tradeoff carried over from the original design, not an oversight.
    """
    item = get_object_or_404(InvItem, pk=item_id)
    try:
        item_code = item.item_id
        item_name = item.name
        item.delete()
        
        # Log the item deletion for audit purposes
        log_action(
            request.user.id, request.user.username, "inventory.item.delete",
            target=f"item:{item_code}",
            detail=f"Deleted item '{item_name}' ({item_code})",
            ip=getattr(request, "client_ip", None)
        )
        
        messages.success(request, f"Item '{item_code}' deleted.")
    except Exception as e:
        messages.error(request, f"Cannot delete item: {e}")
    return redirect("inv_items")


@require_permission("inventory", "edit")
def item_change_location(request, item_id):
    item = get_object_or_404(InvItem, pk=item_id)
    if request.method != "POST":
        return redirect("inv_items")
    new_location = request.POST.get("location", "").strip()
    if not new_location:
        messages.error(request, "Please select a location / room.")
        return redirect(request.META.get("HTTP_REFERER", "inv_items"))
    change_item_location(item, new_location, request.user, "Changed from item/location tab")
    messages.success(request, f"Location updated for {item.item_id}.")
    return redirect(request.META.get("HTTP_REFERER", "inv_items"))


@require_permission("inventory", "create")
def location_create(request):
    if request.method != "POST":
        return redirect("inv_items")
    name = request.POST.get("name", "").strip()
    description = request.POST.get("description", "").strip()
    if not name:
        messages.error(request, "Location / room name is required.")
    elif InvLocation.objects.filter(name__iexact=name).exists():
        messages.warning(request, "That location / room already exists.")
    else:
        InvLocation.objects.create(name=name, description=description, created_by=request.user)
        messages.success(request, f"Location '{name}' created.")
    return redirect(request.META.get("HTTP_REFERER", "inv_items"))
