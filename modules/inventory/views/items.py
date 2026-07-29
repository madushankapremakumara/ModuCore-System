"""
modules/inventory/views/items.py
"""
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages

from core.decorators import require_permission
from core.audit import log_action
from core.models import User
from modules.inventory.models import (
    InvItem, InvCategory, ITEM_TYPE_CHOICES, CONDITION_CHOICES, STATUS_CHOICES,
)

ITEM_TYPES = [c[0] for c in ITEM_TYPE_CHOICES]
CONDITIONS = [c[0] for c in CONDITION_CHOICES]
STATUSES   = [c[0] for c in STATUS_CHOICES]


@require_permission("inventory", "view")
def items(request):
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
        "cat_filter":  int(cat_filter) if cat_filter else None,
        "type_filter": type_filter,
        "stat_filter": stat_filter,
        "item_types":  ITEM_TYPES,
    })


def _item_form_data(request):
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
                "item": data, "mode": "add",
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
            if new_item.item_type == "consumable":
                from modules.inventory.models import InvTransaction
                InvTransaction.objects.create(
                    item=new_item, quantity_change=data["quantity"],
                    transaction_type="initial", quantity_after=data["quantity"],
                    notes="Initial stock entry", performed_by=request.user,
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
        "item": {}, "mode": "add",
    })


@require_permission("inventory", "view")
def item_detail(request, item_id):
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
    item = get_object_or_404(InvItem, pk=item_id)
    cats = InvCategory.objects.order_by("name")
    if request.method == "POST":
        data = _item_form_data(request)
        if not data["name"]:
            messages.error(request, "Item name is required.")
        else:
            try:
                item.name           = data["name"]
                item.description    = data["description"]
                item.quantity       = data["quantity"]
                item.min_quantity   = data["min_quantity"]
                item.unit           = data["unit"]
                item.location       = data["location"]
                item.condition      = data["condition"]
                item.status         = data["status"]
                item.purchase_date  = data["purchase_date"]
                item.purchase_price = data["purchase_price"]
                item.notes          = data["notes"]
                item.save()
                
                # Log the item edit for audit purposes
                log_action(
                    request.user.id, request.user.username, "inventory.item.edit",
                    target=f"item:{item.item_id}",
                    detail=f"Updated item '{item.name}' ({item.item_id})",
                    ip=getattr(request, "client_ip", None)
                )
                
                messages.success(request, "Item updated successfully.")
                return redirect("inv_item_detail", item_id=item.id)
            except Exception as e:
                messages.error(request, f"Error: {e}")
    return render(request, "modules/inventory/item_form.html", {
        "categories": cats, "item_types": ITEM_TYPES,
        "conditions_choices": CONDITION_CHOICES, "statuses_choices": STATUS_CHOICES,
        "item": item, "mode": "edit",
    })


@require_permission("inventory", "delete")
def item_delete(request, item_id):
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
